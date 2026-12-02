param([string]$dll, [string]$typeFilter)
$dir = Split-Path $dll
[AppDomain]::CurrentDomain.add_ReflectionOnlyAssemblyResolve({ param($s, $e)
    $n = (New-Object Reflection.AssemblyName $e.Name).Name
    $p = Join-Path $dir "$n.dll"
    if (Test-Path $p) { [Reflection.Assembly]::ReflectionOnlyLoadFrom($p) } else { [Reflection.Assembly]::ReflectionOnlyLoad($e.Name) } })
$asm = [Reflection.Assembly]::ReflectionOnlyLoadFrom($dll)
$flags = [Reflection.BindingFlags]'Public,NonPublic,Instance,Static,DeclaredOnly'
try { $types = $asm.GetTypes() } catch { $types = $_.Exception.InnerException.Types | ? { $_ } }
foreach ($t in $types) {
  if ($t.FullName -notmatch $typeFilter) { continue }
  "== " + $t.FullName
  foreach ($f in $t.GetFields($flags)) { "  F $($f.FieldType.Name) $($f.Name)" }
  foreach ($m in $t.GetMethods($flags)) { "  M $($m.Name)($(($m.GetParameters()|%{$_.ParameterType.Name}) -join ','))" }
}
