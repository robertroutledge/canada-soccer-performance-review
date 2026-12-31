<#
Creates a free Azure SQL Database with no passwords.
  - Microsoft Entra sign-in only, TLS 1.2 or higher, no "allow all Azure services" rule
  - Only the IP address you give can connect
  - Free tier with AutoPause: it stops at the monthly limit and never bills overage
Needs: Azure CLI (az login first). Use a personal subscription, not an employer's or client's.

Example:
  ./deploy.ps1 -ServerName sql-perfreview-rr01 -MyIp 203.0.113.7
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$')][string]$ServerName,
    [Parameter(Mandatory)][ValidateScript({ [ipaddress]::Parse($_).AddressFamily -eq 'InterNetwork' })][string]$MyIp,
    [string]$ResourceGroup = 'rg-perfreview',
    [string]$DatabaseName = 'perfreview',
    [string]$Location = 'canadacentral'
)
$ErrorActionPreference = 'Stop'
function Invoke-Az { $out = & az @args; if ($LASTEXITCODE -ne 0) { throw "az $($args[0..2] -join ' ') failed" }; $out }

$account = Invoke-Az account show | ConvertFrom-Json
$me = Invoke-Az ad signed-in-user show | ConvertFrom-Json
Write-Host "Subscription: $($account.name)"
Write-Host "Database admin: $($me.userPrincipalName)"
if (-not $PSCmdlet.ShouldProcess("$ServerName/$DatabaseName in $Location", 'Create free Azure SQL Database')) { return }

Invoke-Az group create --name $ResourceGroup --location $Location | Out-Null
Invoke-Az sql server create --name $ServerName --resource-group $ResourceGroup --location $Location `
    --enable-ad-only-auth --external-admin-principal-type User `
    --external-admin-name $me.userPrincipalName --external-admin-sid $me.id `
    --minimal-tls-version 1.2 | Out-Null
Invoke-Az sql server firewall-rule create --name MyComputer --server $ServerName --resource-group $ResourceGroup `
    --start-ip-address $MyIp --end-ip-address $MyIp | Out-Null
Invoke-Az sql db create --name $DatabaseName --server $ServerName --resource-group $ResourceGroup `
    --edition GeneralPurpose --family Gen5 --capacity 2 --compute-model Serverless `
    --use-free-limit true --free-limit-exhaustion-behavior AutoPause | Out-Null

$db = Invoke-Az sql db show --name $DatabaseName --server $ServerName --resource-group $ResourceGroup | ConvertFrom-Json
if (-not $db.useFreeLimit -or $db.freeLimitExhaustionBehavior -ne 'AutoPause') {
    throw 'The database was created but is NOT on the free limit with AutoPause. Check it in the portal now.'
}
Write-Host "`nReady. In this window, run:"
Write-Host "  `$env:AZURE_SQL_SERVER = '$ServerName.database.windows.net'"
Write-Host "  `$env:AZURE_SQL_DATABASE = '$DatabaseName'"
Write-Host "  python -m perfreview run"
