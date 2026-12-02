// Muarrib Arabic font for Oxygen Not Included.
// Loads font.ttf from this mod's folder and returns it wherever the game asks for its Arabic font
// (the translation's strings.po header says "Font: NotoNaskhArabic-Regular"). The game's own font
// stays as a fallback for any character the new font lacks.
using System.IO;
using HarmonyLib;
using KMod;
using TMPro;
using UnityEngine;
using UnityEngine.TextCore;
using UnityEngine.TextCore.LowLevel;

namespace MuarribArabicFont
{
    public class ArabicFontMod : UserMod2
    {
        public const string TargetFont = "NotoNaskhArabic-Regular";
        static string fontPath;
        static TMP_FontAsset font;
        static bool failed;

        public override void OnLoad(Harmony harmony)
        {
            fontPath = Path.Combine(path, "font.ttf");
            base.OnLoad(harmony);  // applies the [HarmonyPatch] classes below
            RtlWrap.Init();
            // Localization may have picked its font before mods loaded: pick again through our patch
            var current = Traverse.Create(typeof(Localization)).Field("currentFontName").GetValue<string>();
            if (current == TargetFont)
                Localization.SwapToLocalizedFont(current);
        }

        internal static TMP_FontAsset Get(TMP_FontAsset original)
        {
            if (font != null || failed)
                return font;
            if (!File.Exists(fontPath))
            {
                failed = true;
                Debug.LogWarning("[Muarrib] font.ttf not found: " + fontPath);
                return null;
            }
            font = TMP_FontAsset.CreateFontAsset(fontPath, 0, 90, 9, GlyphRenderMode.SDFAA, 2048, 2048);
            if (font == null)
            {
                failed = true;
                Debug.LogWarning("[Muarrib] could not load " + fontPath);
                return null;
            }
            font.name = "Muarrib Arabic";
            font.isMultiAtlasTexturesEnabled = true;
            if (original != null)
            {
                font.fallbackFontAssetTable = new System.Collections.Generic.List<TMP_FontAsset> { original };
                font.faceInfo = WithMetricsOf(font.faceInfo, original.faceInfo);
            }
            Debug.Log("[Muarrib] Arabic font loaded: " + fontPath);
            return font;
        }

        // Keep the line height the game's layouts were designed around, so text isn't clipped
        static FaceInfo WithMetricsOf(FaceInfo mine, FaceInfo theirs)
        {
            float k = mine.pointSize / Mathf.Max(1f, theirs.pointSize);
            mine.lineHeight = theirs.lineHeight * k;
            mine.ascentLine = theirs.ascentLine * k;
            mine.descentLine = theirs.descentLine * k;
            return mine;
        }
    }

    [HarmonyPatch(typeof(Localization), "GetFont")]
    public static class Localization_GetFont_Patch
    {
        public static void Postfix(string fontname, ref TMP_FontAsset __result)
        {
            if (fontname != ArabicFontMod.TargetFont)
                return;
            var mine = ArabicFontMod.Get(__result);
            if (mine != null)
                __result = mine;
        }
    }
}
