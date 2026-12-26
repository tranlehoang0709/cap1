"""Local Docker only. Never reads BE/.env or connects via TCP."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / 'schema/001_initial_schema.sql'
SEED = HERE / 'seeds/001_system_data.sql'
LEDGER = """CREATE TABLE schema_migrations (
 version VARCHAR(120) PRIMARY KEY,
 checksum CHAR(64) NOT NULL,
 applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB"""
SOCKET = ['mysql','--no-defaults','--protocol=socket','-uroot','--batch',
          '--raw','--skip-column-names','--default-character-set=utf8mb4','aiva_iot']


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def checksum(path):
    return hashlib.sha256(path.read_text('utf8').encode()).hexdigest()


def local_mysql():
    require(os.getenv('DB_MODE') == 'docker', 'Local Docker mode required')
    instance = os.getenv('AIVA_INSTANCE', '')
    require(re.fullmatch('[a-f0-9]{32}', instance), 'Expected random 32-hex instance ID')
    project = 'aiva_' + instance
    def docker(*args, sql=None):
        result = subprocess.run(['docker','--host','npipe:////./pipe/dockerDesktopLinuxEngine',*args],
                                input=sql, capture_output=True, encoding='utf8', timeout=120)
        require(result.returncode == 0, 'Docker or MySQL operation failed; credentials suppressed')
        return result.stdout.strip()
    cid = docker('ps','-q','--no-trunc','--filter','label=com.docker.compose.project='+project,
                 '--filter','label=com.docker.compose.service=mysql')
    require(re.fullmatch('[0-9a-f]{64}', cid),'Expected exactly one local MySQL container')
    info = json.loads(docker('inspect',cid))[0]
    require(info['Config']['Labels'].get('aiva.instance') == instance and
            info['Config']['Image'] == 'mysql:8.4.13' and
            info['State']['Health']['Status'] == 'healthy', 'Wrong container or health')
    ports = info['NetworkSettings']['Ports']
    require(ports.get('3306/tcp') == [{'HostIp':'127.0.0.1','HostPort':'13306'}]
            and not any(v for k,v in ports.items() if k!='3306/tcp'), 'Unexpected port bindings')
    volume = project + '_mysql_data'
    require(any(m['Destination']=='/var/lib/mysql' and m['Type']=='volume' and
                m['Name']==volume for m in info['Mounts']), 'Unknown MySQL volume')
    labels = json.loads(docker('volume','inspect',volume))[0]['Labels']
    require(labels.get('aiva.instance') == instance and labels.get('com.docker.compose.project') == project,
            'Volume belongs to a different deployment')
    def run(sql):
        return docker('exec','-i',cid,'sh','-ec',
                      'export MYSQL_PWD="$(cat /run/secrets/mysql_root)"; exec "$@"',
                      'mysql-client',*SOCKET,sql='SET NAMES utf8mb4;\n'+sql+'\n')
    require(run('SELECT DATABASE(),CURRENT_USER()')=='aiva_iot\troot@localhost','Wrong database')
    return run


def normalize(ddl):
    # Compare SHOW CREATE in full, including key names, collation and CHECK expressions.
    ddl = re.sub(r'\sAUTO_INCREMENT=\d+', '', ddl)
    return sorted(x.strip().rstrip(',;') for x in ddl.strip().splitlines())


def verify_schema(run):
    source = SCHEMA.read_text('utf8')
    expected = dict(re.findall(r'(CREATE TABLE `(\w+)` \(.*?\) ENGINE=.*?;)', source, re.S))
    require(len(expected)==40,'Unexpected DDL count')
    rows = run("SELECT TABLE_NAME FROM information_schema.tables WHERE table_schema=DATABASE()").splitlines()
    require(set(rows) == set(expected.values()) | {'schema_migrations'},'Unexpected table set')
    for ddl, table in expected.items():
        actual = run('SHOW CREATE TABLE `'+table+'`').split('\t',1)[1]
        require(normalize(ddl)==normalize(actual), 'DDL mismatch: '+table)
    for view,condition,count in [
        ('columns','1',368), ('statistics','SEQ_IN_INDEX=1',129),
        ('table_constraints',"CONSTRAINT_TYPE='PRIMARY KEY'",40),
        ('table_constraints',"CONSTRAINT_TYPE='UNIQUE'",17),
        ('table_constraints',"CONSTRAINT_TYPE='FOREIGN KEY'",71),
        ('table_constraints',"CONSTRAINT_TYPE='CHECK'",5)]:
        value = run(f"SELECT COUNT(*) FROM information_schema.{view} WHERE table_schema=DATABASE() "
                    f"AND table_name<>'schema_migrations' AND {condition}")
        require(value==str(count),f'{view}: {condition}: expected {count}, got {value}')


def verify_seed(run):
    for table,codes in [('roles',"'ADMIN','USER'"),('ai_providers',"'LOCAL','OPENAI','GEMINI'")]:
        value = run(f'SELECT COUNT(DISTINCT code) FROM {table} WHERE code IN ({codes})')
        require(int(value)==len(codes.split(',')), 'Missing system seed: '+table)


def manage(run, init):
    tables = run('SHOW TABLES').splitlines()
    if not tables:
        require(init, 'Empty database')
        run(LEDGER)
    else:
        require('schema_migrations' in tables, 'Nonempty unmanaged database; refusing changes')
    steps = [('001-schema',SCHEMA,verify_schema),('002-seed',SEED,verify_seed)]
    applied = run('SELECT version,checksum FROM schema_migrations ORDER BY version').splitlines()
    records = [name+'\t'+checksum(path) for name,path,_ in steps]
    require(applied==records[:len(applied)], 'Unknown version or changed migration')
    if tables and not applied:
        raise RuntimeError('Incomplete initialization; inspect separate volume before recovery')
    for pos,(name,path,verify) in enumerate(steps):
        if pos >= len(applied):
            require(init,'Pending migration: '+name)
            if pos == 1:
                require(run('SELECT (SELECT COUNT(*) FROM roles)+(SELECT COUNT(*) FROM ai_providers)')=='0',
                        'Partial seed; manual review required')
            # Feed complete SQL to MySQL client, including comments and quoted semicolons.
            run(path.read_text('utf8'))
            verify(run)
            run(f"INSERT INTO schema_migrations(version,checksum) VALUES ('{name}','{checksum(path)}')")
        else:
            verify(run)
    require(run('SELECT version,checksum FROM schema_migrations ORDER BY version').splitlines()==records,
            'Migration ledger changed')


def runtime_user(run, init):
    password = os.getenv('AIVA_RUNTIME_PASSWORD','')
    if init:
        require(re.fullmatch('[a-zA-Z0-9_-]{32,128}',password), 'Use a separate random runtime password')
        if run("SELECT COUNT(*) FROM mysql.user WHERE user='aiva_runtime'")=='0':
            run(f"CREATE USER 'aiva_runtime'@'%' IDENTIFIED BY '{password}'")
            grants = ['GRANT SELECT,INSERT,UPDATE,DELETE ON aiva_iot.`'+t+"` TO 'aiva_runtime'@'%'"
                      for t in run('SHOW TABLES').splitlines() if t!='schema_migrations']
            run(';\n'.join(grants)+';')
    grants = run("SHOW GRANTS FOR 'aiva_runtime'@'%'").splitlines()
    allowed = set(run('SHOW TABLES').splitlines())-{'schema_migrations'}
    for line in grants:
        if line.startswith('GRANT USAGE ON *.* TO '):
            continue
        m = re.fullmatch(r"GRANT SELECT, INSERT, UPDATE, DELETE ON `aiva_iot`\.`(\w+)` TO `aiva_runtime`@`%`",line)
        require(m and m[1] in allowed,'Unexpected runtime privileges')
        allowed.remove(m[1])
    require(not allowed,'Missing runtime grants')


if __name__ == '__main__':
    require(sys.argv[1:] in (['init-db'],['verify-schema']), 'Expected init-db or verify-schema')
    init = sys.argv[1]=='init-db'
    if init:
        require(re.fullmatch('[a-zA-Z0-9_-]{32,128}',os.getenv('AIVA_RUNTIME_PASSWORD','')),
                'Provide a separate runtime password before initialization')
    run = local_mysql()
    manage(run,init)
    runtime_user(run,init)
    print('Schema, migration history, system seed and runtime grants verified.')
