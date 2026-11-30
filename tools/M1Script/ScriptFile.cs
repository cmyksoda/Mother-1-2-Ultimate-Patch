using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace M1Script
{
    // The editable MOTHER 1 script: numbered main-script entries and strings that are patched in place.
    class ScriptFile
    {
        static readonly Regex EntryLine = new Regex(@"^([0-9A-F]{3})[:=] (.*)$");
        static readonly Regex InPlaceLine = new Regex(@"^@([0-9A-F]{6}): (.*)$");

        public SortedDictionary<int, string> Entries { get; } = new SortedDictionary<int, string>();
        public SortedDictionary<int, string> InPlace { get; } = new SortedDictionary<int, string>();

        public static ScriptFile Load(string path)
        {
            var script = new ScriptFile();
            string[] lines = File.ReadAllLines(path, Encoding.UTF8);
            for (int i = 0; i < lines.Length; i++)
            {
                string line = lines[i];
                if (line.Length == 0 || line.StartsWith("//"))
                    continue;

                Match entry = EntryLine.Match(line);
                Match inPlace = InPlaceLine.Match(line);
                if (entry.Success)
                    script.Add(script.Entries, entry, i + 1);
                else if (inPlace.Success)
                    script.Add(script.InPlace, inPlace, i + 1);
                else
                    throw new FormatException($"{path}, line {i + 1}: expected \"NNN: text\" or \"@ADDRESS: text\"");
            }
            return script;
        }

        void Add(SortedDictionary<int, string> target, Match match, int lineNumber)
        {
            int key = Convert.ToInt32(match.Groups[1].Value, 16);
            if (target.ContainsKey(key))
                throw new FormatException($"Line {lineNumber}: {match.Groups[1].Value} appears twice");
            target[key] = match.Groups[2].Value;
        }
    }
}
