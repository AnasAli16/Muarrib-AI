// Muarrib TMP Arabic: a BepInEx 5 plugin for Unity games that draw text with TextMeshPro.
//  - Builds a TMP font asset at runtime from arabic_sdf.png + arabic_sdf.txt (made by Muarrib)
//    and adds it as a fallback to every TMP font the game loads, so Arabic glyphs render.
//  - Turns on TMP's right-to-left layout for texts that contain Arabic, so lines wrap in the
//    right order (Muarrib sends Arabic in logical order with only Latin runs pre-reversed).
// TMP is reached by reflection so the same DLL works whichever assembly ships TMP.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using BepInEx;
using UnityEngine;

namespace Muarrib
{
    [BepInPlugin("muarrib.tmp.arabic", "Muarrib TMP Arabic", "1.0.0")]
    public class TmpArabic : BaseUnityPlugin
    {
        const BindingFlags Inst = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;
        Type tFont, tFace, tGlyph, tText, tKerning, tUtil;
        // TMP 1.4+ (Unity 2019.4 and later, TMP 3.x in 2022): glyphs come from UnityEngine.TextCore
        Type tFaceNew, tGlyphNew, tMetrics, tRect, tChar;
        ScriptableObject arabic;
        Texture2D atlas;
        Dictionary<string, float> face = new Dictionary<string, float>();
        string faceName = "Muarrib Arabic";
        List<float[]> glyphs = new List<float[]>();
        readonly HashSet<int> patchedFonts = new HashSet<int>();
        PropertyInfo pText, pRtl;
        MethodInfo mForce;
        float nextScan;
        // Muarrib's «font and display» page (BepInEx/config/muarrib.tmp.arabic.cfg, written by Muarrib)
        bool flipLines = true, mirrorParagraphs = true, mirrorRows = true, fitInside = true;

        void Awake()
        {
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                tFont = tFont ?? asm.GetType("TMPro.TMP_FontAsset");
                tFace = tFace ?? asm.GetType("TMPro.FaceInfo");
                tGlyph = tGlyph ?? asm.GetType("TMPro.TMP_Glyph");
                tText = tText ?? asm.GetType("TMPro.TMP_Text");
                tKerning = tKerning ?? asm.GetType("TMPro.KerningTable");
                tUtil = tUtil ?? asm.GetType("TMPro.TMP_TextUtilities");
                tFaceNew = tFaceNew ?? asm.GetType("UnityEngine.TextCore.FaceInfo");
                tGlyphNew = tGlyphNew ?? asm.GetType("UnityEngine.TextCore.Glyph");
                tMetrics = tMetrics ?? asm.GetType("UnityEngine.TextCore.GlyphMetrics");
                tRect = tRect ?? asm.GetType("UnityEngine.TextCore.GlyphRect");
                tChar = tChar ?? asm.GetType("TMPro.TMP_Character");
            }
            if (tFont == null || tText == null)
            {
                Logger.LogWarning("TextMeshPro not found in this game; nothing to do.");
                enabled = false;
                return;
            }
            pText = tText.GetProperty("text");
            pRtl = tText.GetProperty("isRightToLeftText");
            // ForceMeshUpdate() in old TMP; ForceMeshUpdate(bool ignoreActiveState = false,
            // bool forceTextReparsing = false) in TMP 3.x, which has no overload without arguments
            mForce = tText.GetMethod("ForceMeshUpdate", Type.EmptyTypes);
            if (mForce == null)
                foreach (var m in tText.GetMethods(BindingFlags.Public | BindingFlags.Instance))
                    if (m.Name == "ForceMeshUpdate" && Array.TrueForAll(m.GetParameters(), p => p.IsOptional))
                    { mForce = m; break; }
            flipLines = Config.Bind("Display", "FlipWrappedLines", true,
                "Reverse each wrapped line (old TMP and UI.Text lay Arabic out left to right)").Value;
            mirrorParagraphs = Config.Bind("Display", "MirrorParagraphAlignment", true,
                "Paragraphs (more than one line) aligned left read from the right edge").Value;
            mirrorRows = Config.Bind("Display", "MirrorRows", true,
                "One-line labels placed on one side (label: value) move to the mirror place, with their panel").Value;
            fitInside = Config.Bind("Display", "FitInside", true,
                "A UI.Text title longer than its box gets a smaller font so it stays inside").Value;
            Logger.LogInfo("[display] flip=" + flipLines + " paragraphs=" + mirrorParagraphs + " rows=" + mirrorRows + " fit=" + fitInside);
            try { LoadData(); }
            catch (Exception e) { Logger.LogError("Could not load the Arabic font data: " + e); enabled = false; return; }
            HookTextChanged();
        }

        void LoadData()
        {
            string dir = Path.GetDirectoryName(Info.Location);
            foreach (var line in File.ReadAllLines(Path.Combine(dir, "arabic_sdf.txt")))
            {
                var p = line.Split(' ');
                if (p[0] == "F")
                {
                    float v;
                    if (p[1] == "Name") faceName = string.Join(" ", p, 2, p.Length - 2);
                    else if (float.TryParse(p[2], NumberStyles.Float, CultureInfo.InvariantCulture, out v)) face[p[1]] = v;
                }
                else if (p[0] == "G")
                {
                    var g = new float[8];
                    for (int i = 0; i < 8; i++) g[i] = float.Parse(p[i + 1], CultureInfo.InvariantCulture);
                    glyphs.Add(g);
                }
            }
            atlas = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            byte[] png = File.ReadAllBytes(Path.Combine(dir, "arabic_sdf.png"));
            var conv = Type.GetType("UnityEngine.ImageConversion, UnityEngine.ImageConversionModule");
            var load = conv != null ? conv.GetMethod("LoadImage", new[] { typeof(Texture2D), typeof(byte[]) }) : null;
            if (load != null) load.Invoke(null, new object[] { atlas, png });
            else typeof(Texture2D).GetMethod("LoadImage", new[] { typeof(byte[]) }).Invoke(atlas, new object[] { png });
            atlas.name = faceName + " Atlas";
            atlas.filterMode = FilterMode.Bilinear;
            atlas.wrapMode = TextureWrapMode.Clamp;
            atlas.Apply(false, true);
            Logger.LogInfo("Loaded " + glyphs.Count + " Arabic glyphs, atlas " + atlas.width + "x" + atlas.height);
        }

        static void Set(object o, string name, object value)
        {
            var f = o.GetType().GetField(name, Inst | BindingFlags.FlattenHierarchy);
            if (f != null) { f.SetValue(o, Convert.ChangeType(value, f.FieldType, CultureInfo.InvariantCulture)); return; }
            var p = o.GetType().GetProperty(name, Inst);
            if (p != null && p.CanWrite) p.SetValue(o, Convert.ChangeType(value, p.PropertyType, CultureInfo.InvariantCulture), null);
        }

        static object Get(object o, string name)
        {
            var f = o.GetType().GetField(name, Inst | BindingFlags.FlattenHierarchy);
            if (f != null) return f.GetValue(o);
            var p = o.GetType().GetProperty(name, Inst);
            return p != null ? p.GetValue(o, null) : null;
        }

        int Hash(string s)
        {
            var m = tUtil != null ? tUtil.GetMethod("GetSimpleHashCode", new[] { typeof(string) }) : null;
            return m != null ? (int)m.Invoke(null, new object[] { s }) : s.GetHashCode();
        }

        static FieldInfo FindField(Type t, string name)
        {
            for (; t != null; t = t.BaseType)
            {
                var f = t.GetField(name, Inst | BindingFlags.DeclaredOnly);
                if (f != null) return f;
            }
            return null;
        }

        static void SetField(object o, string name, object value)
        {
            var f = FindField(o.GetType(), name);
            if (f == null) return;
            if (value != null && f.FieldType.IsEnum && value is string) value = Enum.Parse(f.FieldType, (string)value);
            else if (value != null && !f.FieldType.IsInstanceOfType(value))
                value = Convert.ChangeType(value, f.FieldType, CultureInfo.InvariantCulture);
            f.SetValue(o, value);
        }

        Material ArabicMaterial(Material hostMaterial)
        {
            var mat = new Material(hostMaterial);
            mat.name = faceName + " Material";
            mat.SetTexture("_MainTex", atlas);
            mat.SetFloat("_TextureWidth", atlas.width);
            mat.SetFloat("_TextureHeight", atlas.height);
            float pad; face.TryGetValue("Padding", out pad);
            mat.SetFloat("_GradientScale", pad + 1);
            return mat;
        }

        // TMP 1.4+ keeps glyphs in m_GlyphTable (UnityEngine.TextCore.Glyph, rects measured from
        // the atlas' bottom) and characters in m_CharacterTable; FaceInfo is TextCore's struct.
        ScriptableObject BuildNew(Material hostMaterial)
        {
            Func<string, float, float> F = (k, d) => { float v; return face.TryGetValue(k, out v) ? v : d; };
            float asc = F("Ascender", 0), desc = F("Descender", 0), aw = F("AtlasWidth", atlas.width), ah = F("AtlasHeight", atlas.height);
            object fi = Activator.CreateInstance(tFaceNew);
            Set(fi, "familyName", faceName);
            Set(fi, "styleName", "Regular");
            Set(fi, "pointSize", F("PointSize", 48));
            Set(fi, "scale", F("Scale", 1));
            Set(fi, "lineHeight", F("LineHeight", asc - desc));
            Set(fi, "ascentLine", asc);
            Set(fi, "capLine", asc * 0.75f);
            Set(fi, "meanLine", asc * 0.5f);
            Set(fi, "baseline", F("Baseline", 0));
            Set(fi, "descentLine", desc);
            Set(fi, "superscriptOffset", F("SuperscriptOffset", asc));
            Set(fi, "superscriptSize", F("SubSize", 0.5f));
            Set(fi, "subscriptOffset", F("SubscriptOffset", desc / 2));
            Set(fi, "subscriptSize", F("SubSize", 0.5f));
            Set(fi, "underlineOffset", F("Underline", desc / 2));
            Set(fi, "underlineThickness", F("UnderlineThickness", 3));
            Set(fi, "strikethroughOffset", asc / 3);
            Set(fi, "strikethroughThickness", F("UnderlineThickness", 3));
            Set(fi, "tabWidth", F("TabWidth", 40));

            var fa = ScriptableObject.CreateInstance(tFont);
            fa.name = faceName;
            fa.hideFlags = HideFlags.DontUnloadUnusedAsset;
            var glyphTable = (IList)Activator.CreateInstance(FindField(tFont, "m_GlyphTable").FieldType);
            var charTable = (IList)Activator.CreateInstance(FindField(tFont, "m_CharacterTable").FieldType);
            var newMetrics = tMetrics.GetConstructor(new[] { typeof(float), typeof(float), typeof(float), typeof(float), typeof(float) });
            var newRect = tRect.GetConstructor(new[] { typeof(int), typeof(int), typeof(int), typeof(int) });
            var newGlyph = tGlyphNew.GetConstructor(new[] { typeof(uint), tMetrics, tRect, typeof(float), typeof(int) });
            ConstructorInfo charUG = tChar.GetConstructor(new[] { typeof(uint), tGlyphNew });
            ConstructorInfo charUFG = tChar.GetConstructor(new[] { typeof(uint), tFont, tGlyphNew });
            for (int i = 0; i < glyphs.Count; i++)
            {
                var g = glyphs[i];
                int x = (int)g[1], y = (int)g[2], w = (int)g[3], h = (int)g[4];
                var metrics = newMetrics.Invoke(new object[] { (float)w, (float)h, g[5], g[6], g[7] });
                var rect = newRect.Invoke(new object[] { x, (int)ah - y - h, w, h });
                var glyph = newGlyph.Invoke(new object[] { (uint)i, metrics, rect, 1f, 0 });
                glyphTable.Add(glyph);
                var ch = charUG != null ? charUG.Invoke(new object[] { (uint)g[0], glyph })
                                        : charUFG.Invoke(new object[] { (uint)g[0], fa, glyph });
                charTable.Add(ch);
            }
            SetField(fa, "m_Version", "1.1.0");  // otherwise TMP "upgrades" it from the empty legacy lists
            SetField(fa, "m_FaceInfo", fi);
            SetField(fa, "m_GlyphTable", glyphTable);
            SetField(fa, "m_CharacterTable", charTable);
            var texField = FindField(tFont, "m_AtlasTextures");
            if (texField != null) texField.SetValue(fa, new[] { atlas });
            SetField(fa, "m_AtlasWidth", (int)aw);
            SetField(fa, "m_AtlasHeight", (int)ah);
            SetField(fa, "m_AtlasPadding", (int)F("Padding", 5));
            SetField(fa, "m_AtlasRenderMode", "SDFAA");
            SetField(fa, "m_AtlasPopulationMode", "Static");
            var mat = ArabicMaterial(hostMaterial);
            Set(fa, "material", mat);
            var read = tFont.GetMethod("ReadFontAssetDefinition", Type.EmptyTypes);
            if (read != null) read.Invoke(fa, null);
            Logger.LogInfo("Created Arabic TMP font (TextCore) from material " + hostMaterial.name + " (" + hostMaterial.shader.name + "), "
                           + charTable.Count + " characters");
            return fa;
        }

        ScriptableObject Build(Material hostMaterial)
        {
            if (tFace == null || tGlyph == null)
            {
                if (tFaceNew == null || tGlyphNew == null || tMetrics == null || tRect == null || tChar == null)
                    throw new Exception("Unknown TextMeshPro version: no glyph types found");
                return BuildNew(hostMaterial);
            }
            var fi = Activator.CreateInstance(tFace);
            Set(fi, "Name", faceName);
            foreach (var kv in face) Set(fi, kv.Key, kv.Value);

            var arr = Array.CreateInstance(tGlyph, glyphs.Count);
            for (int i = 0; i < glyphs.Count; i++)
            {
                var g = glyphs[i];
                var gl = Activator.CreateInstance(tGlyph);
                Set(gl, "id", (int)g[0]); Set(gl, "x", g[1]); Set(gl, "y", g[2]);
                Set(gl, "width", g[3]); Set(gl, "height", g[4]); Set(gl, "xOffset", g[5]);
                Set(gl, "yOffset", g[6]); Set(gl, "xAdvance", g[7]); Set(gl, "scale", 1f);
                arr.SetValue(gl, i);
            }

            var fa = ScriptableObject.CreateInstance(tFont);
            fa.name = faceName;
            fa.hideFlags = HideFlags.DontUnloadUnusedAsset;
            tFont.GetMethod("AddFaceInfo").Invoke(fa, new[] { fi });
            tFont.GetMethod("AddGlyphInfo").Invoke(fa, new object[] { arr });
            var addKern = tFont.GetMethod("AddKerningInfo");
            if (addKern != null && tKerning != null) addKern.Invoke(fa, new[] { Activator.CreateInstance(tKerning) });

            var typeField = tFont.GetField("fontAssetType");
            if (typeField != null) typeField.SetValue(fa, Enum.Parse(typeField.FieldType, "SDF"));
            Set(fa, "atlas", atlas);

            var mat = new Material(hostMaterial);
            mat.name = faceName + " Material";
            mat.SetTexture("_MainTex", atlas);
            mat.SetFloat("_TextureWidth", atlas.width);
            mat.SetFloat("_TextureHeight", atlas.height);
            float pad; face.TryGetValue("Padding", out pad);
            mat.SetFloat("_GradientScale", pad + 1);
            Set(fa, "material", mat);
            Set(fa, "hashCode", Hash(fa.name));
            Set(fa, "materialHashCode", Hash(mat.name));
            var read = tFont.GetMethod("ReadFontDefinition");
            if (read != null) read.Invoke(fa, null);
            Logger.LogInfo("Created Arabic TMP font from material " + hostMaterial.name + " (" + hostMaterial.shader.name + ")");
            return fa;
        }

        void Update()
        {
            if (Time.realtimeSinceStartup < nextScan) return;
            nextScan = Time.realtimeSinceStartup + 1f;
            try { ScanFonts(); } catch (Exception e) { Logger.LogError(e); nextScan += 30f; }
        }

        void ScanFonts()
        {
            var fonts = Resources.FindObjectsOfTypeAll(tFont);
            if (arabic == null)
            {
                foreach (var f in fonts)
                {
                    var m = Get(f, "material") as Material;
                    if (m != null && m.shader != null && m.shader.name.Contains("Distance Field") && m.HasProperty("_GradientScale"))
                    {
                        arabic = Build(m);
                        break;
                    }
                }
                if (arabic == null) return;
            }
            foreach (var f in fonts)
            {
                if (f == arabic || !patchedFonts.Add(f.GetInstanceID())) continue;
                // old TMP: fallbackFontAssets; TMP 1.4+/3.x: fallbackFontAssetTable (m_FallbackFontAssetTable)
                IList list = null;
                foreach (var name in new[] { "m_FallbackFontAssetTable", "fallbackFontAssetTable", "fallbackFontAssets" })
                {
                    var fld = FindField(tFont, name);
                    if (fld == null || !typeof(IList).IsAssignableFrom(fld.FieldType)) continue;
                    list = fld.GetValue(f) as IList;
                    if (list == null)
                    {
                        list = (IList)Activator.CreateInstance(fld.FieldType);
                        fld.SetValue(f, list);
                    }
                    break;
                }
                if (list == null) list = Get(f, "fallbackFontAssetTable") as IList;
                if (list != null && !list.Contains(arabic)) list.Add(arabic);
            }
        }

        // ---------------------------------------------------------------- right-to-left
        // Old TMP and Unity's UI.Text lay text out left to right only. Muarrib sends Arabic in
        // reading order (Latin runs pre-reversed), so the game wraps it with the first words on the
        // first line. We then read where each line breaks and reverse every line on its own,
        // which gives right-to-left text with lines still in top-to-bottom order.
        readonly Dictionary<int, string> produced = new Dictionary<int, string>();
        Type tUiText;
        const char NL = (char)10, CR = (char)13;
        float nextText;

        // Muarrib's translation file (the same one XUnity reads). Some games set text in ways XUnity
        // doesn't catch, so we also look texts up here ourselves.
        readonly Dictionary<string, string> dict = new Dictionary<string, string>();
        Font osFont;
        PropertyInfo pUiFont;
        const string BSN = "\\n";

        void HookTextChanged()
        {
            tUiText = Type.GetType("UnityEngine.UI.Text, UnityEngine.UI");
            if (tUiText != null) pUiFont = tUiText.GetProperty("font");
            try { LoadDictionary(); } catch (Exception e) { Logger.LogWarning("No translation file: " + e.Message); }
        }

        void LoadDictionary()
        {
            string file = Path.Combine(Path.Combine(Path.Combine(Path.Combine(Paths.BepInExRootPath, "Translation"), "ar"), "Text"), "_Muarrib.txt");
            foreach (var line in File.ReadAllLines(file))
            {
                int eq = -1;
                for (int i = 0; i < line.Length; i++)
                {
                    if (line[i] == '\\') { i++; continue; }
                    if (line[i] == '=') { eq = i; break; }
                }
                if (eq <= 0) continue;
                string k = Unescape(line.Substring(0, eq)), v = Unescape(line.Substring(eq + 1));
                dict[k] = v;
                string k2 = k.Replace(BSN, NL.ToString());
                if (!dict.ContainsKey(k2)) dict[k2] = v;
            }
            Logger.LogInfo("Loaded " + dict.Count + " translations");
        }

        readonly HashSet<string> missed = new HashSet<string>();
        Dictionary<string, string> upper;

        static string Escape(string s)
        {
            var sb = new System.Text.StringBuilder();
            foreach (char ch in s)
            {
                if (ch < ' ' || ch > '~') sb.Append("\\u" + ((int)ch).ToString("X4"));
                else sb.Append(ch);
            }
            return sb.ToString();
        }

        static string Unescape(string s)
        {
            var sb = new System.Text.StringBuilder(s.Length);
            for (int i = 0; i < s.Length; i++)
            {
                char ch = s[i];
                if (ch == '\\' && i + 1 < s.Length)
                {
                    char n = s[++i];
                    if (n == 'n') sb.Append(NL);
                    else if (n == 'r') sb.Append(CR);
                    else sb.Append(n);
                }
                else sb.Append(ch);
            }
            return sb.ToString();
        }

        string Lookup(string s)
        {
            if (string.IsNullOrEmpty(s) || dict.Count == 0) return null;
            string v;
            if (dict.TryGetValue(s, out v)) return v;
            string t = s.Trim();
            if (dict.TryGetValue(t, out v)) return v;
            if (dict.TryGetValue(t.Replace(BSN, NL.ToString()), out v)) return v;
            // some games upper-case text before showing it
            if (upper == null)
            {
                upper = new Dictionary<string, string>();
                foreach (var kv in dict) upper[kv.Key.ToUpperInvariant()] = kv.Value;
            }
            if (upper.TryGetValue(t.Replace(BSN, NL.ToString()).ToUpperInvariant(), out v)) return v;
            return null;
        }

        void LateUpdate()
        {
            if (Time.realtimeSinceStartup < nextText) return;
            nextText = Time.realtimeSinceStartup + 0.1f;
            try
            {
                foreach (var o in UnityEngine.Object.FindObjectsOfType(tText)) Fix((Component)o, true);
                if (tUiText != null)
                    foreach (var o in UnityEngine.Object.FindObjectsOfType(tUiText)) Fix((Component)o, false);
                foreach (var tm in UnityEngine.Object.FindObjectsOfType<TextMesh>())
                    if (HasArabic(tm.text)) LogFont("TextMesh", tm.name, tm.font != null ? tm.font.name : "-");
            }
            catch (Exception e) { Logger.LogError(e); nextText += 10f; }
        }

        // Which font draws each Arabic text: tells Muarrib what to give Arabic letters to
        readonly HashSet<string> fontLogged = new HashSet<string>();
        // One line per text with what decides its size and place, to see layout problems in the log
        readonly HashSet<int> described = new HashSet<int>();
        // [chars] which font TMP took each letter from, and letters it laid out but drew nothing for
        // (a font earlier in the fallback chain that maps a letter to an empty glyph hides ours)
        readonly HashSet<int> charsLogged = new HashSet<int>();

        void LogChars(Component c)
        {
            if (charsLogged.Count >= 40 || !charsLogged.Add(c.GetInstanceID())) return;
            try
            {
                var info = tText.GetProperty("textInfo").GetValue(c, null);
                int n = Convert.ToInt32(Get(info, "characterCount"));
                var chars = (Array)Get(info, "characterInfo");
                var byFont = new Dictionary<string, List<string>>();
                var hidden = new List<string>();
                for (int i = 0; i < n && i < chars.Length; i++)
                {
                    var ci = chars.GetValue(i);
                    char ch = (char)Get(ci, "character");
                    if (ch == ' ' || ch == NL) continue;
                    var fa = Get(ci, "fontAsset") as UnityEngine.Object;
                    string fn = fa != null ? fa.name : "null";
                    List<string> l;
                    if (!byFont.TryGetValue(fn, out l)) byFont[fn] = l = new List<string>();
                    string code = ((int)ch).ToString("X4");
                    if (!l.Contains(code)) l.Add(code);
                    var vis = Get(ci, "isVisible");
                    if (vis is bool && !(bool)vis && !hidden.Contains(code)) hidden.Add(code);
                }
                var sb = new System.Text.StringBuilder("[chars] " + c.name);
                foreach (var kv in byFont) sb.Append(" | " + kv.Key + ": " + string.Join(" ", kv.Value.ToArray()));
                if (hidden.Count > 0) sb.Append(" | invisible: " + string.Join(" ", hidden.ToArray()));
                Logger.LogInfo(sb.ToString());
                if (charsLogged.Count == 1) LogFallbacks(Get(c, "font"));
            }
            catch (Exception e) { Logger.LogWarning("[chars] " + e.Message); }
        }

        void LogFallbacks(object font)
        {
            var seen = new HashSet<object>();
            var sb = new System.Text.StringBuilder("[fallbacks]");
            Action<object, int> walk = null;
            walk = (f, depth) =>
            {
                if (f == null || depth > 4 || !seen.Add(f)) return;
                var o = f as UnityEngine.Object;
                sb.Append(" " + new string('>', depth) + (o != null ? o.name : "?") + "(" + Get(f, "atlasPopulationMode") + ")");
                var list = Get(f, "fallbackFontAssetTable") as IList ?? Get(f, "fallbackFontAssets") as IList;
                if (list != null) foreach (var x in list) walk(x, depth + 1);
            };
            walk(font, 0);
            var settings = AppDomain.CurrentDomain.GetAssemblies();
            foreach (var asm in settings)
            {
                var ts = asm.GetType("TMPro.TMP_Settings");
                if (ts == null) continue;
                var p = ts.GetProperty("fallbackFontAssets", BindingFlags.Public | BindingFlags.Static);
                var glist = p != null ? p.GetValue(null, null) as IList : null;
                if (glist != null) { sb.Append(" || global:"); foreach (var x in glist) walk(x, 1); }
                break;
            }
            Logger.LogInfo(sb.ToString());
        }

        void Describe(Component c, bool tmp, string s, int lines)
        {
            if (!described.Add(c.GetInstanceID())) return;
            try
            {
                var t = c.GetType();
                Func<string, string> g = n =>
                {
                    var pp = t.GetProperty(n);
                    if (pp == null) return "-";
                    var v = pp.GetValue(c, null);
                    return v == null ? "null" : v.ToString();
                };
                var rt = c.transform as RectTransform;
                string info = tmp
                    ? "size=" + g("fontSize") + " auto=" + g("enableAutoSizing") + " min=" + g("fontSizeMin") + " max=" + g("fontSizeMax")
                      + " overflow=" + g("OverflowMode") + g("overflowMode") + " wrap=" + g("enableWordWrapping") + " rich=" + g("richText")
                      + " lineSp=" + g("lineSpacing")
                    : "size=" + g("fontSize") + " best=" + g("resizeTextForBestFit") + " rich=" + g("supportRichText")
                      + " hOver=" + g("horizontalOverflow") + " vOver=" + g("verticalOverflow") + " lineSp=" + g("lineSpacing");
                bool masked = c.GetComponentInParent(Type.GetType("UnityEngine.UI.RectMask2D, UnityEngine.UI")) != null
                           || c.GetComponentInParent(Type.GetType("UnityEngine.UI.Mask, UnityEngine.UI")) != null;
                string path = c.name;
                for (var tr = c.transform.parent; tr != null && path.Length < 200; tr = tr.parent) path = tr.name + "/" + path;
                var prt = c.transform.parent as RectTransform;
                string sib = "";
                if (prt != null) for (int i = 0; i < prt.childCount && i < 8; i++) sib += prt.GetChild(i).name + ",";
                string boxes = "";
                var corners = new Vector3[4];
                int lv = 0;
                for (var tr = c.transform as RectTransform; tr != null && lv < 6; tr = tr.parent as RectTransform, lv++)
                {
                    tr.GetWorldCorners(corners);
                    boxes += " | " + tr.name + " [" + corners[0].x.ToString("F0") + ".." + corners[2].x.ToString("F0") + "] pivot=" + tr.pivot.x;
                }
                Logger.LogInfo("[boxes] " + c.name + boxes);
                Logger.LogInfo("[place] " + path + " x=" + c.transform.localPosition.x + " parentRect=" + (prt != null ? prt.rect.ToString() : "-") + " siblings=" + sib);
                Logger.LogInfo("[text] " + t.Name + " " + c.name + " lines=" + lines + " align=" + g("alignment")
                    + " rect=" + (rt != null ? rt.rect.size.ToString() : "-") + " mask=" + masked + " " + info + " text=" + Escape(s));
            }
            catch (Exception e) { Logger.LogWarning("describe: " + e.Message); }
        }

        void LogFont(string type, string name, string font)
        {
            if (fontLogged.Add(type + "|" + name + "|" + font))
                Logger.LogInfo("[font] " + type + " " + name + " -> " + font);
        }

        string FontName(Component c, bool tmp)
        {
            try
            {
                var f = tmp ? tText.GetProperty("font").GetValue(c, null) as UnityEngine.Object
                            : pUiFont.GetValue(c, null) as UnityEngine.Object;
                return f != null ? f.name : "-";
            }
            catch { return "?"; }
        }

        // Muarrib shrinks a long translation with <size=80%> (TMP's form). Unity's UI.Text only knows
        // sizes in pixels, so turn the percentage into pixels of this text's own size.
        static readonly System.Text.RegularExpressions.Regex rxPct =
            new System.Text.RegularExpressions.Regex("<size=([0-9]+)%>");
        string PercentSizes(Component c, string s)
        {
            if (s.IndexOf("%>", StringComparison.Ordinal) < 0) return s;
            var pSize = tUiText.GetProperty("fontSize");
            int size = pSize != null ? Convert.ToInt32(pSize.GetValue(c, null)) : 0;
            if (size <= 0) return s;
            return rxPct.Replace(s, m => "<size=" + Math.Max(1, size * int.Parse(m.Groups[1].Value) / 100) + ">");
        }

        // Arabic reads from the right: a text the game aligns left is shown aligned right (and the
        // other way round). The game's own alignment comes back when the text is no longer Arabic.
        readonly Dictionary<int, int> origAlign = new Dictionary<int, int>();
        // A one-line label sits beside something: its value (Cuphead's options keep labels and values
        // in two separate columns), a button icon, a slider. Mirror the whole panel that holds them:
        // the first container clearly wider than the text, all its children reflected around its
        // centre once, and every side-aligned text inside it (Arabic or not, like "2560x1440")
        // aligned toward the other side. A row then reads label, value from the right.
        readonly HashSet<int> mirroredPanels = new HashSet<int>();
        // Columns under a plain object: reflect each around the middle of all of them (world space),
        // then mirror inside each column.
        static RectTransform MirrorGroup(Transform g)
        {
            var cols = new List<RectTransform>();
            float lo = float.MaxValue, hi = float.MinValue;
            var k = new Vector3[4];
            for (int i = 0; i < g.childCount; i++)
            {
                var ch = g.GetChild(i) as RectTransform;
                if (ch == null) continue;
                ch.GetWorldCorners(k);
                lo = Mathf.Min(lo, k[0].x); hi = Mathf.Max(hi, k[2].x);
                cols.Add(ch);
            }
            if (cols.Count == 0) return null;
            float mid = (lo + hi) * 0.5f;
            RectTransform card = null;
            // the axis is the centre of the card around the menu when there is one (Cuphead's options
            // card): the columns' own span is lopsided, which threw the Back button off the card
            for (var up = g.parent; up != null; up = up.parent)
            {
                var box = up as RectTransform;
                if (box == null) continue;
                if (box.GetComponent("Canvas") != null && !(box.parent is RectTransform)) break;
                box.GetWorldCorners(k);
                mid = (k[0].x + k[2].x) * 0.5f;
                card = box;
                break;
            }
            foreach (var ch in cols)
            {
                ch.GetWorldCorners(k);
                float dx = 2f * mid - (k[0].x + k[2].x);
                ch.position = ch.position + new Vector3(dx, 0f, 0f);
                MirrorTree(ch, 0);
            }
            return card;
        }

        // Reflect every child around the panel's centre line, then each child's own children around
        // theirs: together a full left-right mirror of the panel, while texts stay readable.
        static void MirrorTree(RectTransform a, int depth)
        {
            float cx = a.rect.center.x;
            for (int i = 0; i < a.childCount; i++)
            {
                var ch = a.GetChild(i) as RectTransform;
                if (ch == null) continue;
                var r = ch.rect;
                var pos = ch.localPosition;
                float x = 2f * cx - pos.x - (r.xMin + r.xMax) * ch.localScale.x;
                ch.localPosition = new Vector3(x, pos.y, pos.z);
                if (depth < 6) MirrorTree(ch, depth + 1);
            }
        }
        readonly HashSet<int> panelText = new HashSet<int>();
        void MirrorPanelFor(Component c)
        {
            try
            {
                var rt = c.transform as RectTransform;
                if (rt == null) return;
                // walk up to the first level where this item sits off to one side of its parent
                // (Cuphead: the "Labels" column on the left of the options card)
                // Walk up to the level where this item sits off to one side of its parent, and mirror
                // that panel. Cuphead's menus are plain objects holding RectTransform columns
                // (Labels | Values), so when the climb reaches such an object, mirror its columns
                // as one group around their combined middle instead.
                Transform panel = null;
                bool group = false;
                for (RectTransform n = rt; ; )
                {
                    var par = n.parent as RectTransform;
                    if (par == null)
                    {
                        if (n != rt && n.parent != null && n.GetComponent("Canvas") == null) { panel = n.parent; group = true; }
                        break;
                    }
                    if (par.GetComponent("Canvas") != null && !(par.parent is RectTransform)) break;  // the screen itself
                    var nr = n.rect;
                    float centre = n.localPosition.x + (nr.xMin + nr.xMax) * 0.5f * n.localScale.x;
                    if (Mathf.Abs(centre - par.rect.center.x) > par.rect.width * 0.1f + 1f) { panel = par; break; }
                    n = par;
                }
                if (panel == null || !mirroredPanels.Add(panel.GetInstanceID())) return;
                RectTransform card = group ? MirrorGroup(panel) : (RectTransform)panel;
                if (!group) MirrorTree(card, 0);
                var a = panel;
                foreach (var t in new[] { tUiText, tText })
                {
                    if (t == null) continue;
                    foreach (var o in a.GetComponentsInChildren(t, true))
                    {
                        var tc = (Component)o;
                        if (!Sided(tc)) continue;
                        Mirror(tc, t == tText, true);
                        panelText.Add(tc.GetInstanceID());
                        if (card != null) fitBox[tc.GetInstanceID()] = card;
                    }
                }
                Logger.LogInfo("[mirror] " + a.name + " (" + a.childCount + " children)");
            }
            catch (Exception e) { Logger.LogWarning("mirror panel: " + e.Message); }
        }

        // A label in a mirrored panel may be longer in Arabic than the card has room for: shrink its
        // font just enough to stay inside (UI.Text; the game's own size comes back with new text)
        readonly Dictionary<int, RectTransform> fitBox = new Dictionary<int, RectTransform>();
        readonly Dictionary<int, int> origSize = new Dictionary<int, int>();
        void FitInside(Component c)
        {
            RectTransform card;
            int id = c.GetInstanceID();
            if (!fitBox.TryGetValue(id, out card) || card == null) return;
            try
            {
                var pSize = tUiText.GetProperty("fontSize");
                int size = Convert.ToInt32(pSize.GetValue(c, null)), orig;
                if (!origSize.TryGetValue(id, out orig)) { orig = size; origSize[id] = orig; }
                if (size != orig) { pSize.SetValue(c, orig, null); size = orig; }
                var rt = (RectTransform)c.transform;
                float need = Convert.ToSingle(tUiText.GetProperty("preferredWidth").GetValue(c, null)) * rt.lossyScale.x;
                var k = new Vector3[4];
                rt.GetWorldCorners(k);
                float tl = k[0].x, tr = k[2].x;
                card.GetWorldCorners(k);
                float margin = (k[2].x - k[0].x) * 0.04f, cl = k[0].x + margin, cr = k[2].x - margin;
                string an = Enum.GetName(typeof(TextAnchor), c.GetType().GetProperty("alignment").GetValue(c, null)) ?? "";
                float room = an.Contains("Left") ? cr - tl : an.Contains("Right") ? tr - cl : cr - cl;
                if (room > 1f && need > room)
                    pSize.SetValue(c, Math.Max(10, (int)(size * room / need)), null);
            }
            catch (Exception e) { Logger.LogWarning("fit: " + e.Message); }
        }

        static bool Sided(Component c)
        {
            var p = c.GetType().GetProperty("alignment");
            if (p == null) return false;
            string n = Enum.GetName(p.PropertyType, p.GetValue(c, null)) ?? "";
            return n.Contains("Left") || n.Contains("Right");
        }

        readonly Dictionary<int, Vector3> origPos = new Dictionary<int, Vector3>();
        void MirrorPlace(Component c, bool on)
        {
            var rt = c.transform as RectTransform;
            if (rt == null) return;
            int id = c.GetInstanceID();
            Vector3 orig;
            if (!on)
            {
                if (origPos.TryGetValue(id, out orig)) { rt.localPosition = orig; origPos.Remove(id); }
                return;
            }
            var prt = rt.parent as RectTransform;
            if (prt == null) return;
            if (!origPos.TryGetValue(id, out orig)) { orig = rt.localPosition; origPos[id] = orig; }
            // the box [x+xMin, x+xMax] mirrored around the parent's centre line
            var r = rt.rect;
            float x = 2f * prt.rect.center.x - orig.x - r.xMin - r.xMax;
            if (Mathf.Abs(rt.localPosition.x - x) > 0.5f)
                rt.localPosition = new Vector3(x, rt.localPosition.y, rt.localPosition.z);
        }

        void Mirror(Component c, bool tmp, bool arabic)
        {
            try
            {
                var p = c.GetType().GetProperty("alignment");
                if (p == null || !p.CanWrite) return;
                int id = c.GetInstanceID();
                int cur = Convert.ToInt32(p.GetValue(c, null));
                int orig;
                if (!arabic)
                {
                    if (panelText.Contains(id)) return;  // lives in a mirrored panel: stays flipped
                    if (origAlign.TryGetValue(id, out orig))
                    {
                        if (cur != orig) p.SetValue(c, Enum.ToObject(p.PropertyType, orig), null);
                        origAlign.Remove(id);
                    }
                    return;
                }
                if (!origAlign.TryGetValue(id, out orig)) { orig = cur; origAlign[id] = orig; }
                // By name, not number: old TMP numbers its options 0,1,2... (Center = 5) while new TMP
                // uses bit flags (Center = 514), and UI.Text's TextAnchor is different again. Every
                // one of them spells the side out: TopLeft/TopRight, UpperLeft/UpperRight, Left/Right.
                string name = Enum.GetName(p.PropertyType, orig);
                if (name == null) return;
                string flipped = name.Contains("Left") ? name.Replace("Left", "Right")
                               : name.Contains("Right") ? name.Replace("Right", "Left") : name;
                if (flipped == name || !Enum.IsDefined(p.PropertyType, flipped)) return;
                int want = Convert.ToInt32(Enum.Parse(p.PropertyType, flipped));
                if (cur != want) p.SetValue(c, Enum.ToObject(p.PropertyType, want), null);
            }
            catch (Exception e) { Logger.LogWarning("alignment: " + e.Message); }
        }

        void Fix(Component c, bool tmp)
        {
            var prop = tmp ? pText : tUiText.GetProperty("text");
            string s = prop.GetValue(c, null) as string;
            int id = c.GetInstanceID();
            string done;
            if (produced.TryGetValue(id, out done) && done == s) return;
            if (!HasArabic(s))
            {
                string tr = Lookup(s);
                if (tr == null)
                {
                    produced.Remove(id);
                    Mirror(c, tmp, false);
                    if (!string.IsNullOrEmpty(s) && s.Trim().Length > 1 && missed.Add(s))
                        Logger.LogInfo("[miss] " + c.GetType().Name + " " + c.name + ": " + Escape(s));
                    return;
                }
                s = tr;
            }
            LogFont(c.GetType().Name, c.name, FontName(c, tmp));
            // TMP turns a literal \n into a line break, but not once the line is reversed (n\)
            s = s.Replace(BSN, NL.ToString());
            if (!tmp) s = PercentSizes(c, s);
            prop.SetValue(c, s, null);
            List<int> starts = tmp ? TmpLineStarts(c) : UiLineStarts(c, s);
            // Only paragraphs read from the right edge: one-line labels sit in the game's columns,
            // where moving them breaks the layout (Cuphead's options and controls screens)
            // Paragraphs: read from the right edge. One-line labels that the game puts on one side
            // (a label left of its value, text right of a button icon): move them to the mirror
            // place in their parent too, so a row reads label-then-value from the right.
            bool para = starts.Count > 1, sided = Sided(c);
            Mirror(c, tmp, (para && mirrorParagraphs) || (sided && mirrorRows));
            if (!para && sided && mirrorRows) MirrorPanelFor(c);
            Describe(c, tmp, s, starts.Count);
            if (tmp) LogChars(c);
            if (!tmp && fitInside) FitInside(c);
            var sb = new System.Text.StringBuilder();
            for (int i = 0; i < starts.Count; i++)
            {
                int a = starts[i], b = i + 1 < starts.Count ? starts[i + 1] : s.Length;
                if (a >= b) continue;
                string line = s.Substring(a, b - a).TrimEnd(' ', NL, CR);
                if (sb.Length > 0) sb.Append(NL);
                line = line.TrimStart(NL, CR);
                sb.Append(flipLines ? ReverseLine(line) : line);
            }
            string vis = sb.ToString();
            produced[id] = vis;
            prop.SetValue(c, vis, null);
        }

        List<int> TmpLineStarts(Component c)
        {
            var starts = new List<int> { 0 };
            var ps = mForce.GetParameters();
            var args = new object[ps.Length];
            for (int i = 0; i < ps.Length; i++) args[i] = ps[i].DefaultValue;
            mForce.Invoke(c, args.Length > 0 ? args : null);
            var info = tText.GetProperty("textInfo").GetValue(c, null);
            int lines = (int)Get(info, "lineCount");
            var lineInfo = (Array)Get(info, "lineInfo");
            var chars = (Array)Get(info, "characterInfo");
            for (int i = 1; i < lines; i++)
            {
                int first = (int)Get(lineInfo.GetValue(i), "firstCharacterIndex");
                int src = Convert.ToInt32(Get(chars.GetValue(first), "index"));
                if (src > starts[starts.Count - 1]) starts.Add(src);
            }
            return starts;
        }

        List<int> UiLineStarts(Component c, string s)
        {
            var starts = new List<int> { 0 };
            var rt = c.transform as RectTransform;
            if (rt == null) return starts;
            var settings = tUiText.GetMethod("GetGenerationSettings").Invoke(c, new object[] { rt.rect.size });
            var gen = new TextGenerator();
            typeof(TextGenerator).GetMethod("Populate").Invoke(gen, new[] { s, settings });
            foreach (var l in gen.lines)
                if (l.startCharIdx > starts[starts.Count - 1] && l.startCharIdx < s.Length) starts.Add(l.startCharIdx);
            return starts;
        }

        static string ReverseLine(string line)
        {
            // tokens: <rich text tags> stay whole, everything else is one character
            var toks = new List<string>();
            for (int i = 0; i < line.Length; i++)
            {
                if (line[i] == '<')
                {
                    int j = line.IndexOf('>', i);
                    if (j > i) { toks.Add(line.Substring(i, j - i + 1)); i = j; continue; }
                }
                toks.Add(line[i].ToString());
            }
            toks.Reverse();
            // a reversed line has each closing tag before its opening tag: swap them back
            var stack = new List<int>();
            for (int i = 0; i < toks.Count; i++)
            {
                string t = toks[i];
                if (t.Length < 3 || t[0] != '<') continue;
                if (t[1] == '/') stack.Add(i);
                else if (stack.Count > 0 && !t.StartsWith("<sprite"))
                {
                    int j = stack[stack.Count - 1];
                    stack.RemoveAt(stack.Count - 1);
                    toks[i] = toks[j]; toks[j] = t;
                }
            }
            return string.Concat(toks.ToArray());
        }

        static bool HasArabic(string s)
        {
            if (string.IsNullOrEmpty(s)) return false;
            foreach (char ch in s)
                if ((ch >= '؀' && ch <= 'ۿ') || (ch >= 'ﭐ' && ch <= '﷿') || (ch >= 'ﹰ' && ch <= '﻿'))
                    return true;
            return false;
        }
    }
}
