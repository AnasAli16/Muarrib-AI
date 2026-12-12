// Muarrib Arabic font for Risk of Rain 2 (loaded by the game's own ModLoader from Mods/<id>/).
// The game's TextMeshPro fonts have no Arabic letters, so this adds font.ttf from the mod folder
// as a fallback: every text keeps its original font and only Arabic glyphs come from ours.
using System.Collections.Generic;
using System.IO;
using RoR2.Modding;
using TMPro;
using UnityEngine;
using UnityEngine.TextCore.LowLevel;

[assembly: ModAssemblyControllerType(typeof(MuarribArabicFont.Entry))]

namespace MuarribArabicFont
{
    public static class Entry
    {
        public const string Id = "Muarrib_ArabicFont";
        static TMP_FontAsset arabic;

        // Called by RoR2's ModLoader once the game has started
        public static void PostLaunch(RoR2Mod mod)
        {
            string path = Path.GetFullPath(Path.Combine(Application.dataPath, "..", "Mods", Id, "font.ttf"));
            if (!File.Exists(path))
            {
                Debug.LogWarning("[Muarrib] font.ttf not found: " + path);
                return;
            }
            // Font(path) with a directory loads the file (Font(name) without one looks up an OS font)
            var font = new Font(path);
            arabic = TMP_FontAsset.CreateFontAsset(font, 90, 9, GlyphRenderMode.SDFAA, 2048, 2048,
                                                   AtlasPopulationMode.Dynamic, true);
            if (arabic == null || !arabic.HasCharacter('ﺍ', false, true))
            {
                Debug.LogWarning("[Muarrib] could not build an Arabic font from " + path);
                return;
            }
            arabic.name = "Muarrib Arabic";
            Object.DontDestroyOnLoad(arabic);

            var global = TMP_Settings.fallbackFontAssets;
            if (global != null && !global.Contains(arabic))
                global.Add(arabic);
            // Some fonts carry their own fallback list that is searched first: add ours there too
            foreach (var fa in Resources.FindObjectsOfTypeAll<TMP_FontAsset>())
                AddTo(fa);
            // Texts are stored in logical order; TMP's own right-to-left layout then wraps lines
            // top-to-bottom correctly, which a pre-reversed string can't do
            TMPro_EventManager.TEXT_CHANGED_EVENT.Add(OnTextChanged);
            Canvas.willRenderCanvases += ApplyPending;
            Debug.Log("[Muarrib] Arabic fallback font ready: " + path);
        }

        static readonly HashSet<int> flipped = new HashSet<int>();
        static readonly HashSet<int> mirrored = new HashSet<int>();
        static readonly List<TMP_Text> pending = new List<TMP_Text>();

        // Fires at the end of a mesh rebuild. Changing properties here is lost (TMP clears its
        // dirty flags right after), so queue the text and rebuild it before the frame renders.
        static void OnTextChanged(Object obj)
        {
            var t = obj as TMP_Text;
            if (t == null)
                return;
            bool arabic = HasArabic(t.text);
            if (arabic != flipped.Contains(t.GetInstanceID()) && !pending.Contains(t))
                pending.Add(t);
        }

        static void ApplyPending()
        {
            if (pending.Count == 0)
                return;
            var batch = pending.ToArray();
            pending.Clear();
            foreach (var t in batch)
            {
                if (t == null)
                    continue;
                int id = t.GetInstanceID();
                bool arabic = HasArabic(t.text);
                if (arabic == flipped.Contains(id))
                    continue;
                if (arabic)
                    flipped.Add(id);
                else
                    flipped.Remove(id);
                t.isRightToLeftText = arabic;
                // Only paragraphs move to the right edge; one-line labels keep their place, since
                // their layout (icons, checkboxes, arrows) was built around it
                if (arabic && t.textInfo != null && t.textInfo.lineCount > 1)
                {
                    mirrored.Add(id);
                    t.alignment = Mirror(t.alignment);
                }
                else if (!arabic && mirrored.Remove(id))
                    t.alignment = Mirror(t.alignment);
                try { t.ForceMeshUpdate(); }
                catch (System.Exception e) { Debug.LogWarning("[Muarrib] " + e.Message); }
            }
        }

        static bool HasArabic(string s)
        {
            if (string.IsNullOrEmpty(s))
                return false;
            foreach (char c in s)
                if ((c >= '؀' && c <= 'ۿ') || (c >= 'ﭐ' && c <= '﷿') || (c >= 'ﹰ' && c <= '﻿'))
                    return true;
            return false;
        }

        // Left <-> Right, keeping the vertical part (TextAlignmentOptions = vertical | horizontal flags)
        static TextAlignmentOptions Mirror(TextAlignmentOptions a)
        {
            int v = (int)a, h = v & 0xFF;
            if (h == (int)HorizontalAlignmentOptions.Left)
                return (TextAlignmentOptions)((v & ~0xFF) | (int)HorizontalAlignmentOptions.Right);
            if (h == (int)HorizontalAlignmentOptions.Right)
                return (TextAlignmentOptions)((v & ~0xFF) | (int)HorizontalAlignmentOptions.Left);
            return a;
        }

        static void AddTo(TMP_FontAsset fa)
        {
            if (fa == null || fa == arabic)
                return;
            if (fa.fallbackFontAssetTable == null)
                fa.fallbackFontAssetTable = new System.Collections.Generic.List<TMP_FontAsset>();
            if (!fa.fallbackFontAssetTable.Contains(arabic))
                fa.fallbackFontAssetTable.Add(arabic);
        }
    }
}
