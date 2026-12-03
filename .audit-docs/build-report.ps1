param([string]$DataPath)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -AssemblyName System.IO.Compression
$root='F:/codecapstone/tichhopv5'
$pages=Get-Content -LiteralPath $DataPath -Raw -Encoding UTF8 | ConvertFrom-Json
$parts=[Collections.Generic.List[string]]::new()
$used=[Collections.Generic.HashSet[string]]::new()
function Esc([string]$s){[Security.SecurityElement]::Escape($s)}
function Para([string]$s,[string]$style='Normal'){
 $parts.Add('<w:p><w:pPr><w:pStyle w:val="'+$style+'"/></w:pPr><w:r><w:t xml:space="preserve">'+(Esc $s)+'</w:t></w:r></w:p>')
}
function Extract($item,[bool]$isCode=$true){
 $lines=[IO.File]::ReadAllLines((Join-Path $root $item.path),[Text.Encoding]::UTF8)
 if($item.to -gt $lines.Length){throw "Invalid line range"}
 Para ($item.path+' | dòng '+$item.from+' đến '+$item.to) 'Source'
 [void]$used.Add($item.path)
 for($i=[int]$item.from;$i -le [int]$item.to;$i++){
  $s=$lines[$i-1]
  if($isCode){
   $prefix=('{0,4} | ' -f $i)
   if($s.Length -eq 0){Para $prefix 'Code';continue}
   for($offset=0;$offset -lt $s.Length;$offset+=84){
    $take=[Math]::Min(84,$s.Length-$offset)
    $lead=if($offset -eq 0){$prefix}else{'     > '}
    Para ($lead+$s.Substring($offset,$take)) 'Code'
   }
  } else {Para ($i.ToString()+' | '+$s) 'Quote'}
 }
}
for($idx=0;$idx -lt $pages.Count;$idx++){
 $pg=$pages[$idx]
 if($idx -gt 0){$parts.Add('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')}
 Para $pg.title $(if($pg.kind -eq 'cover'){'Title'}else{'Heading1'})
 foreach($p in $pg.paras){Para $p}
 if($pg.summary){
  foreach($row in $pg.summary){Para ($row[0]+' | '+$row[1]+' | '+$row[2]) 'Summary'}
 }
 foreach($s in $pg.snippets){Extract $s $true}
 foreach($s in $pg.docQuotes){Extract $s $false}
 foreach($p in $pg.after){Para $p}
 foreach($s in $pg.snippetsAfter){Extract $s $true}
 foreach($p in $pg.end){Para $p}
}
$parts.Add('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
Para 'Danh mục bằng chứng và nhận diện source' 'Heading1'
Para 'Mã SHA256 xác định phiên bản file tại thời điểm xuất báo cáo; không phải mã commit hay xác nhận release. Số dòng được ghi tại mỗi đoạn trích.'
$manifest=@()
foreach($rel in ($used | Sort-Object)){
 $hash=(Get-FileHash -LiteralPath (Join-Path $root $rel) -Algorithm SHA256).Hash
 Para $rel 'Source'
 Para ('SHA256 '+$hash) 'Hash'
 $manifest += [pscustomobject]@{path=$rel;sha256=$hash}
}
Para 'Tài liệu gốc: AIVA_IoT_Documents_Final_v2.zip. Bản trích text phục vụ đối chiếu nằm ở .audit-docs; số dòng text không phải số trang của tài liệu gốc.'
Para 'Không có code sửa lỗi trong báo cáo. Các hướng xử lý là đề xuất để nhóm chốt nghiệp vụ trước khi triển khai.'
$styles=@'
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="21"/><w:color w:val="000000"/><w:lang w:val="vi-VN"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="110" w:line="260" w:lineRule="auto"/><w:widowControl/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:after="240"/></w:pPr><w:rPr><w:b/><w:sz w:val="44"/><w:color w:val="000000"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:outlineLvl w:val="0"/><w:spacing w:after="180"/></w:pPr><w:rPr><w:b/><w:sz w:val="30"/><w:color w:val="000000"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Source"><w:name w:val="Source"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="100" w:after="65"/></w:pPr><w:rPr><w:b/><w:sz w:val="18"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="0" w:line="195" w:lineRule="exact"/><w:ind w:left="60"/><w:widowControl w:val="0"/></w:pPr><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="16"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="180"/><w:spacing w:after="140"/></w:pPr><w:rPr><w:i/><w:sz w:val="20"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Summary"><w:name w:val="Summary"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="100"/></w:pPr><w:rPr><w:sz w:val="20"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Hash"><w:name w:val="Hash"/><w:basedOn w:val="Code"/><w:pPr><w:spacing w:after="85"/></w:pPr><w:rPr><w:sz w:val="14"/></w:rPr></w:style>
</w:styles>
'@
$doc='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+($parts -join '')+'<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:header="400" w:footer="400"/></w:sectPr></w:body></w:document>'
$content='<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>'
$rels='<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
$docrels='<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
$core='<?xml version="1.0" encoding="UTF-8"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Đối chiếu tài liệu và source code AIVA IoT</dc:title><dc:creator>AIVA IoT</dc:creator></cp:coreProperties>'
[void][IO.Directory]::CreateDirectory((Join-Path $root 'reports'))
$out=Join-Path $root 'reports/AIVA_IoT_Doi_chieu_tai_lieu_source_code_2026-12-02.docx'
if(Test-Path -LiteralPath $out){throw 'Output already exists'}
$zip=[IO.Compression.ZipFile]::Open($out,[IO.Compression.ZipArchiveMode]::Create)
try{
 $entries=@{'[Content_Types].xml'=$content;'_rels/.rels'=$rels;'word/document.xml'=$doc;'word/styles.xml'=$styles;'word/_rels/document.xml.rels'=$docrels;'docProps/core.xml'=$core}
 foreach($name in $entries.Keys){
  [xml]$validate=$entries[$name]
  $entry=$zip.CreateEntry($name)
  $sw=[IO.StreamWriter]::new($entry.Open(),[Text.UTF8Encoding]::new($false))
  try{$sw.Write($entries[$name])}finally{$sw.Dispose()}
 }
}finally{$zip.Dispose()}
$manifest | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root '.audit-docs/report-source-manifest.json') -Encoding UTF8
$verify=[IO.Compression.ZipFile]::OpenRead($out)
try{
 $r=[IO.StreamReader]::new($verify.GetEntry('word/document.xml').Open())
 try{[xml]$x=$r.ReadToEnd()}finally{$r.Dispose()}
 $ns=[Xml.XmlNamespaceManager]::new($x.NameTable)
 $ns.AddNamespace('w','http://schemas.openxmlformats.org/wordprocessingml/2006/main')
 Write-Output ('DOCX: '+$out)
 Write-Output ('Code display paragraphs: '+$x.SelectNodes('//w:p[w:pPr/w:pStyle[@w:val="Code"]]', $ns).Count)
 Write-Output ('Explicit sections/pages: '+($x.SelectNodes('//w:br[@w:type="page"]',$ns).Count+1))
 Write-Output ('XML parts valid; package entries: '+$verify.Entries.Count)
}finally{$verify.Dispose()}
