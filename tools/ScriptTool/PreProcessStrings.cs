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
        private static readonly Regex code_regex = new Regex(@"\[[^\]]*\]");

        // Each overlay line is "^L123^" plus a new body for that label, which runs to the next label or line end.
        // Only text and [01 FF] line breaks may differ from the original body.
        public static string ApplyOverlay(string m12Strings, string overlay)
        {
            foreach (string line in overlay.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
            {
                Match label = label_regex.Match(line);
                if (!label.Success || label.Index != 0)
                    throw new FormatException("Overlay line does not start with a label: " + line);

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
