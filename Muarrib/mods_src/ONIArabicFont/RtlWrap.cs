// Right-to-left line wrapping for Muarrib's Arabic text.
// The translation ships each line already shaped and in visual order (left to right on screen), so
// numbers and names the game inserts at runtime stay readable. But TextMeshPro wraps a long visual
// line from its left end, which is the END of an Arabic sentence: the paragraph comes out with its
// lines in reverse order (the second line on top).
// Fix: reverse each paragraph back to reading order, let TMP find the line breaks on that, then
// reverse each wrapped line on its own. Lines then read top to bottom, each one right to left.
using System.Collections.Generic;
using System.Text;
using TMPro;
using UnityEngine;

namespace MuarribArabicFont
{
    public static class RtlWrap
    {
        const char NL = (char)10, CR = (char)13;
        static readonly List<TMP_Text> pending = new List<TMP_Text>();
        // what we last put in each text, and the game's text it came from
        static readonly Dictionary<int, string> produced = new Dictionary<int, string>();
        static readonly Dictionary<int, string> source = new Dictionary<int, string>();
        static readonly HashSet<int> mirrored = new HashSet<int>();
        static bool busy;

        public static void Init()
        {
            TMPro_EventManager.TEXT_CHANGED_EVENT.Add(OnTextChanged);
            Canvas.willRenderCanvases += ApplyPending;
            Debug.Log("[Muarrib] right-to-left line wrapping on");
        }

        // Fires after TMP rebuilt a text. Editing it here is lost, so queue it for before the frame renders.
        static void OnTextChanged(Object obj)
        {
            if (busy)
                return;
            var t = obj as TMP_Text;
            if (t != null && !pending.Contains(t))
                pending.Add(t);
        }

        static void ApplyPending()
        {
            if (pending.Count == 0)
                return;
            var batch = pending.ToArray();
            pending.Clear();
            busy = true;
            try
            {
                foreach (var t in batch)
                {
                    if (t == null)
                        continue;
                    try { Apply(t); }
                    catch (System.Exception e) { Debug.LogWarning("[Muarrib] wrap: " + e.Message); }
                }
            }
            finally { busy = false; }
        }

        static void Apply(TMP_Text t)
        {
            int id = t.GetInstanceID();
            string s = t.text;
            string done;
            bool ours = produced.TryGetValue(id, out done) && done == s;
            if (ours)
            {
                // our own text: redo it only if it no longer fits (the box got narrower)
                if (t.textInfo == null || t.textInfo.lineCount <= Count(s, NL) + 1)
                    return;
                s = source[id];
            }
            else
            {
                produced.Remove(id);
                source.Remove(id);
                if (!HasArabic(s))
                {
                    Unmirror(t, id);
                    return;
                }
                // a single wrapped line, or wrapping off: nothing to reorder
                if (t.textInfo == null || t.textInfo.lineCount <= Count(s, NL) + 1)
                    return;
            }

            // 1. reading order: each paragraph reversed on its own (paragraph order is already right)
            var paras = s.Split(NL);
            for (int i = 0; i < paras.Length; i++)
                paras[i] = ReverseLine(paras[i].TrimEnd(CR));
            string logical = string.Join(NL.ToString(), paras);
            t.text = logical;
            t.ForceMeshUpdate();

            // 2. where TMP breaks the lines of the reading-order text
            var starts = new List<int> { 0 };
            var info = t.textInfo;
            for (int i = 1; i < info.lineCount; i++)
            {
                int first = info.lineInfo[i].firstCharacterIndex;
                if (first < 0 || first >= info.characterCount)
                    continue;
                int at = info.characterInfo[first].index;
                if (at > starts[starts.Count - 1] && at < logical.Length)
                    starts.Add(at);
            }

            // 3. each line back to visual order; tags open across a break are closed and reopened
            var sb = new StringBuilder();
            var open = new List<string>();
            for (int i = 0; i < starts.Count; i++)
            {
                int a = starts[i], b = i + 1 < starts.Count ? starts[i + 1] : logical.Length;
                string line = logical.Substring(a, b - a).Trim(' ', NL, CR);
                string carried = string.Concat(open.ToArray());
                Track(line, open);
                var close = new StringBuilder();
                for (int k = open.Count - 1; k >= 0; k--)
                    close.Append("</").Append(TagName(open[k])).Append('>');
                if (sb.Length > 0)
                    sb.Append(NL);
                sb.Append(ReverseLine(carried + line + close));
            }
            string vis = sb.ToString();
            produced[id] = vis;
            source[id] = s;
            t.text = vis;
            if (!mirrored.Contains(id))
            {
                mirrored.Add(id);
                t.alignment = Mirror(t.alignment);
            }
            t.ForceMeshUpdate();
        }

        static void Unmirror(TMP_Text t, int id)
        {
            if (mirrored.Remove(id))
                t.alignment = Mirror(t.alignment);
        }

        static int Count(string s, char c)
        {
            int n = 0;
            foreach (char ch in s)
                if (ch == c)
                    n++;
            return n;
        }

        static List<string> Tokens(string line)
        {
            // rich text tags stay whole, everything else is one character
            var toks = new List<string>();
            for (int i = 0; i < line.Length; i++)
            {
                if (line[i] == '<')
                {
                    int j = line.IndexOf('>', i);
                    if (j > i)
                    {
                        toks.Add(line.Substring(i, j - i + 1));
                        i = j;
                        continue;
                    }
                }
                toks.Add(line[i].ToString());
            }
            return toks;
        }

        static string TagName(string tag)
        {
            int i = tag[1] == '/' ? 2 : 1, j = i;
            while (j < tag.Length && (char.IsLetter(tag[j]) || tag[j] == '-'))
                j++;
            return tag.Substring(i, j - i).ToLowerInvariant();
        }

        // Tags that need a closing tag (the rest, like <sprite=..> or <br>, stand alone)
        static readonly HashSet<string> Paired = new HashSet<string> {
            "b", "i", "u", "s", "color", "size", "link", "style", "font", "mark", "sub", "sup", "smallcaps",
            "lowercase", "uppercase", "allcaps", "alpha", "cspace", "mspace", "voffset", "indent", "margin",
            "align", "nobr", "line-height", "material", "width", "rotate", "gradient" };

        // Update the list of tags still open after this line
        static void Track(string line, List<string> open)
        {
            foreach (var tok in Tokens(line))
            {
                if (tok.Length < 3 || tok[0] != '<')
                    continue;
                string name = TagName(tok);
                if (!Paired.Contains(name))
                    continue;
                if (tok[1] != '/')
                    open.Add(tok);
                else
                    for (int k = open.Count - 1; k >= 0; k--)
                        if (TagName(open[k]) == name)
                        {
                            open.RemoveAt(k);
                            break;
                        }
            }
        }

        static string ReverseLine(string line)
        {
            var toks = Tokens(line);
            toks.Reverse();
            // a reversed line has each closing tag before its opening tag: swap them back
            var stack = new List<int>();
            for (int i = 0; i < toks.Count; i++)
            {
                string tok = toks[i];
                if (tok.Length < 3 || tok[0] != '<' || !Paired.Contains(TagName(tok)))
                    continue;
                if (tok[1] == '/')
                    stack.Add(i);
                else if (stack.Count > 0)
                {
                    int j = stack[stack.Count - 1];
                    stack.RemoveAt(stack.Count - 1);
                    toks[i] = toks[j];
                    toks[j] = tok;
                }
            }
            return string.Concat(toks.ToArray());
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
    }
}
