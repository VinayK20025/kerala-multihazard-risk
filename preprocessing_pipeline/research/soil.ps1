param([string]$Database, [string]$OutputFile, [string]$Ids)
$ErrorActionPreference = 'Stop'
if ($Ids -notmatch '^\d+(,\d+)*$') { throw 'Expected numeric soil identifiers' }
$soilConnection = New-Object -ComObject ADODB.Connection
try {
    $soilConnection.Mode = 1
    $soilConnection.Open("Provider=Microsoft.ACE.OLEDB.12.0;Data Source=$Database;Mode=Read;")
    $soilFields = 'HWSD2_SMU_ID, [SEQUENCE], SHARE, TOPDEP, BOTDEP, SAND, SILT, CLAY, BULK, ORG_CARBON, TEXTURE_USDA, DRAINAGE, AWC, ROOT_DEPTH'
    $soilRows = $soilConnection.Execute("SELECT $soilFields FROM HWSD2_LAYERS WHERE LAYER='D1' AND HWSD2_SMU_ID IN ($Ids)")
    $header = ($soilRows.Fields | ForEach-Object {$_.Name}) -join [char]9
    [System.IO.File]::WriteAllText($OutputFile, $header + [char]13 + $soilRows.GetString())
} finally {
    if ($soilConnection.State) { $soilConnection.Close() }
}
