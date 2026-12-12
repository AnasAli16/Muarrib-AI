param([string]$dll, [string]$typeFilter = ".")
$dir = Split-Path $dll
[AppDomain]::CurrentDomain.add_ReflectionOnlyAssemblyResolve({ param($s, $e)
    $n = (New-Object Reflection.AssemblyName $e.Name).Name
    $p = Join-Path $dir "$n.dll"
    if (Test-Path $p) { [Reflection.Assembly]::ReflectionOnlyLoadFrom($p) } else { [Reflection.Assembly]::ReflectionOnlyLoad($e.Name) } })
$asm = [Reflection.Assembly]::ReflectionOnlyLoadFrom($dll)
# opcode table
$ops = @{}
foreach ($f in [Reflection.Emit.OpCodes].GetFields()) { $o = $f.GetValue($null); $ops[[int]($o.Value -band 0xFFFF)] = $o }
$flags = [Reflection.BindingFlags]'Public,NonPublic,Instance,Static,DeclaredOnly'
try { $types = $asm.GetTypes() } catch { $types = $_.Exception.InnerException.Types | ? { $_ } }
foreach ($t in $types) {
  if ($t.FullName -notmatch $typeFilter) { continue }
  foreach ($m in @($t.GetMethods($flags)) + @($t.GetConstructors($flags))) {
    try { $body = $m.GetMethodBody() } catch { "!!! $($m.Name): $_"; continue }
    if (-not $body) { continue }
    "### $($t.FullName)::$($m.Name)"
    $il = $body.GetILAsByteArray(); $i = 0
    while ($i -lt $il.Length) {
      $pos = $i; $b = $il[$i++]
      if ($b -eq 0xFE) { $code = 0xFE00 -bor $il[$i++] } else { $code = $b }
      $op = $ops[[int]$code]
      if (-not $op) { "  ?? $b"; break }
      $arg = ""
      switch ($op.OperandType) {
        'InlineNone' {}
        'ShortInlineBrTarget' { $sb = [int]$il[$i]; if ($sb -gt 127) { $sb -= 256 }; $arg = $sb + $i + 1; $i += 1 }
        'ShortInlineI' { $arg = $il[$i]; $i += 1 }
        'ShortInlineVar' { $arg = $il[$i]; $i += 1 }
        'InlineVar' { $i += 2 }
        'InlineI' { $arg = [BitConverter]::ToInt32($il, $i); $i += 4 }
        'InlineBrTarget' { $arg = [BitConverter]::ToInt32($il, $i) + $i + 4; $i += 4 }
        'InlineI8' { $i += 8 } 'InlineR' { $arg = [BitConverter]::ToDouble($il, $i); $i += 8 } 'ShortInlineR' { $arg = [BitConverter]::ToSingle($il, $i); $i += 4 }
        'InlineSwitch' { $n = [BitConverter]::ToInt32($il, $i); $i += 4 + 4 * $n }
        'InlineString' { $tok = [BitConverter]::ToInt32($il, $i); $i += 4; $arg = '"' + $m.Module.ResolveString($tok) + '"' }
        default {
          $tok = [BitConverter]::ToInt32($il, $i); $i += 4
          try { $r = $m.Module.ResolveMember($tok, $t.GetGenericArguments(), $null); $arg = "$($r.DeclaringType.Name)::$($r.Name)" } catch { $arg = "tok$tok" }
        }
      }
      "  {0:X4} {1} {2}" -f $pos, $op.Name, $arg
    }
  }
}
