# Checks the digital signature of one file.
param([Parameter(Mandatory)][string]$Path)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$s = Get-AuthenticodeSignature -LiteralPath $Path
@{ status = "$($s.Status)"; subject = "$($s.SignerCertificate.Subject)" } | ConvertTo-Json -Compress
