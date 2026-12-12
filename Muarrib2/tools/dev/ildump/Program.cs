using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Emit;
using System.Runtime.Loader;

// usage: ildump <dll> <typeRegex> [methodRegex]
var dll = Path.GetFullPath(args[0]);
var dir = Path.GetDirectoryName(dll)!;
var ctx = new AssemblyLoadContext("dump", true);
ctx.Resolving += (c, n) => { var p = Path.Combine(dir, n.Name + ".dll"); return File.Exists(p) && n.Name != "netstandard" && n.Name != "mscorlib" ? c.LoadFromAssemblyPath(p) : null; };
var asm = ctx.LoadFromAssemblyPath(dll);
var ops = new Dictionary<int, OpCode>();
foreach (var f in typeof(OpCodes).GetFields()) { var o = (OpCode)f.GetValue(null)!; ops[o.Value & 0xFFFF] = o; }
var tre = new System.Text.RegularExpressions.Regex(args[1]);
var mre = new System.Text.RegularExpressions.Regex(args.Length > 2 ? args[2] : ".");
Type[] types;
try { types = asm.GetTypes(); } catch (ReflectionTypeLoadException e) { types = e.Types.Where(t => t != null).ToArray()!; }
const BindingFlags F = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static | BindingFlags.DeclaredOnly;
foreach (var t in types)
{
    if (!tre.IsMatch(t.FullName ?? "")) continue;
    foreach (var m in t.GetMethods(F).Cast<MethodBase>().Concat(t.GetConstructors(F)))
    {
        if (!mre.IsMatch(m.Name)) continue;
        byte[]? il;
        try { il = m.GetMethodBody()?.GetILAsByteArray(); } catch (Exception e) { Console.WriteLine($"!!! {m.Name}: {e.Message}"); continue; }
        if (il == null) continue;
        Console.WriteLine($"### {t.FullName}::{m.Name}");
        int i = 0;
        while (i < il.Length)
        {
            int pos = i; int code = il[i++];
            if (code == 0xFE) code = 0xFE00 | il[i++];
            if (!ops.TryGetValue(code, out var op)) { Console.WriteLine($"  ?? {code:X}"); break; }
            string arg = "";
            switch (op.OperandType)
            {
                case OperandType.InlineNone: break;
                case OperandType.ShortInlineBrTarget: arg = ((sbyte)il[i] + i + 1).ToString("X4"); i += 1; break;
                case OperandType.ShortInlineI: case OperandType.ShortInlineVar: arg = il[i].ToString(); i += 1; break;
                case OperandType.InlineVar: i += 2; break;
                case OperandType.InlineI: arg = BitConverter.ToInt32(il, i).ToString(); i += 4; break;
                case OperandType.InlineBrTarget: arg = (BitConverter.ToInt32(il, i) + i + 4).ToString("X4"); i += 4; break;
                case OperandType.InlineI8: case OperandType.InlineR: i += 8; break;
                case OperandType.ShortInlineR: i += 4; break;
                case OperandType.InlineSwitch: i += 4 + 4 * BitConverter.ToInt32(il, i); break;
                case OperandType.InlineString: arg = "\"" + m.Module.ResolveString(BitConverter.ToInt32(il, i)) + "\""; i += 4; break;
                default:
                    int tok = BitConverter.ToInt32(il, i); i += 4;
                    try
                    {
                        var r = m.Module.ResolveMember(tok, t.IsGenericType ? t.GetGenericArguments() : null, m.IsGenericMethod ? m.GetGenericArguments() : null);
                        arg = r is Type ty ? ty.FullName ?? ty.Name : $"{r!.DeclaringType?.Name}::{r.Name}";
                    }
                    catch { arg = $"tok{tok:X8}"; }
                    break;
            }
            Console.WriteLine($"  {pos:X4} {op.Name} {arg}");
        }
    }
}
