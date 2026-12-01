using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

namespace ScriptTool
{
    static class PreProcessStrings
    {
        private static string date_command_str = "\\date";
        // SOURCE_DATE_EPOCH makes builds reproducible, so a build can be checked byte for byte.
        private static DateTime currentTime = Environment.GetEnvironmentVariable("SOURCE_DATE_EPOCH") is string epoch
            ? DateTimeOffset.FromUnixTimeSeconds(long.Parse(epoch)).UtcDateTime
            : DateTime.UtcNow;

        private static readonly Regex label_regex = new Regex(@"\^L\d+\^");
        private static readonly Regex named_label_regex = new Regex(@"^\^[A-Za-z][A-Za-z0-9_]*\^");
        private static readonly Regex numbered_look_regex = new Regex(@"^\^L\d");
        private static readonly Regex code_regex = new Regex(@"\[[^\]]*\]");

        // Overlay lines (blank and // lines are skipped): "^L123^ text" replaces that label's body (only text and [01 FF] may differ),
        // "^name^ text" adds a label at the end of the script, and "@tpt-primary 716 name" (or tpt-secondary) points
        // that text pointer table entry at a label.
        public static string ApplyOverlay(string m12Strings, string overlay)
        {
            foreach (string line in OverlayLines(overlay).Where(text => !text.StartsWith("@", StringComparison.Ordinal)))
            {
                Match label = label_regex.Match(line);
                if (!label.Success || label.Index != 0)
                {
                    m12Strings = AddLabel(m12Strings, line);
                    continue;
                }

                int bodyStart = m12Strings.IndexOf(label.Value, StringComparison.Ordinal);
                if (bodyStart < 0)
                    throw new FormatException("Overlay label is not in the script: " + label.Value);
                bodyStart += label.Length;

                Match nextLabel = label_regex.Match(m12Strings, bodyStart);
                int lineEnd = m12Strings.IndexOfAny(new[] { '\r', '\n' }, bodyStart);
                int bodyEnd = Math.Min(
                    nextLabel.Success ? nextLabel.Index : m12Strings.Length,
                    lineEnd >= 0 ? lineEnd : m12Strings.Length);

                string oldBody = m12Strings.Substring(bodyStart, bodyEnd - bodyStart);
                string newBody = line.Substring(label.Length);
                if (NonBreakCodes(oldBody) != NonBreakCodes(newBody))
                    throw new FormatException("Overlay changes control codes in " + label.Value);

                m12Strings = m12Strings.Substring(0, bodyStart) + newBody + m12Strings.Substring(bodyEnd);
            }
            return m12Strings;
        }

        public static string RedirectKey(string tableFile, int index)
        {
            return tableFile + ":" + index;
        }

        // The overlay's "@tpt-primary 716 name" lines, by RedirectKey, with the line kept for error messages.
        public static Dictionary<string, (string Label, string Line)> ReadPointerRedirects(string overlay)
        {
            var redirects = new Dictionary<string, (string Label, string Line)>();
            foreach (string line in OverlayLines(overlay).Where(text => text.StartsWith("@", StringComparison.Ordinal)))
            {
                string[] parts = line.Substring(1).Split(' ');
                bool isTable = parts.Length == 3 && (parts[0] == "tpt-primary" || parts[0] == "tpt-secondary");
                if (!isTable || !int.TryParse(parts[1], out int index))
                    throw new FormatException("Overlay pointer line is not \"@tpt-primary INDEX label\": " + line);
                redirects[RedirectKey("m12-" + parts[0], index)] = (parts[2], line);
            }
            return redirects;
        }

        private static IEnumerable<string> OverlayLines(string overlay)
        {
            return overlay.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
                .Where(text => !text.StartsWith("//", StringComparison.Ordinal));
        }

        private static string AddLabel(string m12Strings, string line)
        {
            Match label = named_label_regex.Match(line);
            if (!label.Success)
                throw new FormatException("Overlay line does not start with a label: " + line);
            if (numbered_look_regex.IsMatch(label.Value))
                throw new FormatException("Overlay label " + label.Value + " looks like a numbered label; "
                    + "only an existing ^L123^ may start with L and a digit");
            if (m12Strings.Contains(label.Value))
                throw new FormatException("Overlay label is already in the script: " + label.Value);
            return m12Strings + (m12Strings.EndsWith("\n") ? "" : "\n") + line + "\n";
        }

        private static string NonBreakCodes(string body)
        {
            return String.Concat(code_regex.Matches(body).Select(m => m.Value).Where(code => code != "[01 FF]"));
        }

        public static string PrepareMainText(string m12Strings)
        {
            string result = m12Strings.Replace(date_command_str, currentTime.ToString());
            return result;
        }
    }
}
