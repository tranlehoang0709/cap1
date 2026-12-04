$ErrorActionPreference="Stop"
$here=Split-Path -Parent $MyInvocation.MyCommand.Path
$Comp=if($args.Count){$args[0]}else{Join-Path $here "..\..\managed_components\78__esp-ml307"}
$Comp=(Resolve-Path $Comp).Path
$cc=Join-Path $Comp "src\esp\esp_ssl.cc"; $dh=Join-Path $Comp "src\esp\esp_ssl_diag.h"
$ORIG="D37FFE4B1DCA5CDABA5059C44C606D93972ADC5ED0F1D1E5610FBDF4E7B2E700"
$PATCHED="27F6AD91EB471273B40ADC7EF8ECA53E4FC791D09B9B1AC0AC2DB346A3932BE9"
$DIAG="4DC8B9204B7C1E383CB2DE7EEF5B04C2095CDA7ADD7FC96D59E704CFFF2DD5FF"
function Get-Sha($f){(Get-FileHash $f -Algorithm SHA256).Hash}
if((Get-Sha $cc) -ne $ORIG){throw "esp_ssl.cc hash != original ($ORIG): "+(Get-Sha $cc)}
if(Test-Path $dh){throw "esp_ssl_diag.h already exists"}
Push-Location $Comp
try{ git -c core.autocrlf=false -c core.safecrlf=false apply --unsafe-paths --ignore-whitespace --directory=. (Join-Path $here "esp_ssl.cc.patch"); if($LASTEXITCODE){throw "git -c core.autocrlf=false -c core.safecrlf=false apply failed"} } finally{Pop-Location}
Copy-Item (Join-Path $here "esp_ssl_diag.h") $dh
if((Get-Sha $cc) -ne $PATCHED){throw "patched hash mismatch: "+(Get-Sha $cc)}
if((Get-Sha $dh) -ne $DIAG){throw "diag.h hash mismatch"}
"APPLY OK: esp_ssl.cc=$PATCHED"



