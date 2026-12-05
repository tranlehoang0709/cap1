"""Offline comparison of the same authenticated local raw I2S capture at shifts 12..16."""
import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import sys
import zlib


def load_capture(raw_path, meta_path):
    data = Path(raw_path).read_bytes()
    meta = json.loads(Path(meta_path).read_text(encoding='utf-8'))
    if (not data or len(data) > 512000 or len(data) % 4 or meta['format'] != 's32le'
            or meta['rate'] != 16000 or meta['channels'] != 1 or meta['dropped_samples'] != 0
            or hashlib.sha256(data).hexdigest() != meta['sha256']
            or f'{zlib.crc32(data):08x}' != meta['crc32']):
        raise ValueError('Invalid raw capture contract/checksum')
    offset = 0
    previous_us = -1
    if not 0 < len(meta['frames']) <= 1024: raise ValueError('Invalid frame count')
    for f in meta['frames']:
        if (f['index'] != offset or f['offset'] != offset or f['count'] <= 0
                or f['rate'] != 16000 or f['at_us'] < previous_us):
            raise ValueError('Raw frame discontinuity')
        offset += f['count']; previous_us = f['at_us']
    if offset*4 != len(data): raise ValueError('Raw frame coverage mismatch')
    values = array.array('i',data)
    if values.itemsize != 4: raise ValueError('Host int32 unavailable')
    if sys.byteorder != 'little': values.byteswap()
    return values, meta


def metrics(raw, shift):
    shifted = [x >> shift for x in raw]
    clipped = sum(x > 32767 or x < -32767 for x in shifted)
    pcm = [max(-32767,min(32767,x)) for x in shifted]
    mean = sum(pcm)/len(pcm)
    power = sum(x*x for x in pcm)/len(pcm)
    ac_power = max(0,power-mean*mean)
    return {'samples':len(pcm), 'saturation_samples':clipped,
            'saturation_pct':100*clipped/len(pcm), 'rms':math.sqrt(power),
            'ac_rms':math.sqrt(ac_power), 'dc':mean, 'peak':max(map(abs,pcm))}


def compare(values, segments):
    count=len(values); intervals={}
    for label in ('noise','speech'):
        a,b=segments[label]
        if not 0 <= a < b <= count/16000: raise ValueError('Segment outside capture')
        begin,end=int(a*16000),int(b*16000)
        if begin>=end: raise ValueError('Empty segment')
        intervals[label]=(begin,end)
    a,b=intervals['noise'];c,d=intervals['speech']
    if max(a,c)<min(b,d): raise ValueError('Speech and noise labels overlap')
    result=[]
    for shift in range(12,17):
        row={'shift':shift,'whole':metrics(values,shift)}
        for label,(a,b) in intervals.items(): row[label]=metrics(values[a:b],shift)
        noise=row['noise']['ac_rms']**2; speech=row['speech']['ac_rms']**2
        row['noise_floor_dbfs']=10*math.log10(noise/(32768**2)) if noise>0 else None
        row['speech_plus_noise_to_noise_db']=10*math.log10(speech/noise) if noise>0 and speech>0 else None
        row['estimated_snr_db']=10*math.log10((speech-noise)/noise) if noise>0 and speech>noise else None
        result.append(row)
    return result


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('raw',type=Path);parser.add_argument('metadata',type=Path)
    parser.add_argument('--segments',required=True,type=Path,help='Verified speech/noise intervals in seconds; never inferred from VAD')
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    values,meta=load_capture(args.raw,args.metadata)
    segments=json.loads(args.segments.read_text(encoding='utf-8'))
    report={'input_sha256':meta['sha256'],'duration_s':len(values)/16000, 'max_hook_us':meta.get('max_hook_us'),
            'raw_peak':max(map(abs,values)), 'raw_dc':sum(values)/len(values),
            'low8_zero_pct':100*sum((x&255)==0 for x in values)/len(values),
            'low16_zero_pct':100*sum((x&65535)==0 for x in values)/len(values),
            'negative_samples':sum(x<0 for x in values),'positive_samples':sum(x>0 for x in values),
            'segments':segments,'scaling':compare(values,segments),
            'limits':'SNR is a stationary-noise estimate from verified segments, not microphone datasheet SNR. Bit-zero statistics do not prove wiring or clock alignment. No scaling automatically selected.'}
    with args.output.open('x',encoding='utf-8') as out:json.dump(report,out,indent=2)
    print('RAW_COMPARISON_WRITTEN',args.output)

if __name__=='__main__':main()
