using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace M1Script
{
    // Turns script text into MOTHER 1's bytes. The table file has one "HH glyph" line per byte.
    class CharTable
    {
        const byte OpeningQuote = 0xAC; // the table has a second '"' entry, which closes
        const byte PauseCode = 0x03;
        const byte PauseArgument = 0x02;

        readonly Dictionary<char, byte> glyphs = new Dictionary<char, byte>();
        readonly Dictionary<string, byte> names = new Dictionary<string, byte>(StringComparer.OrdinalIgnoreCase);

        public static CharTable Load(string path)
        {
            var table = new CharTable();
            foreach (string line in File.ReadAllLines(path, Encoding.UTF8))
            {
                if (line.Length == 0 || line.StartsWith("//"))
                    continue;

                byte value = Convert.ToByte(line.Substring(0, 2), 16);
                string glyph = line.Substring(3);
                string name = glyph.Trim('[', ']');
                if (glyph == "_")
                    table.glyphs.TryAdd(' ', value);
                else if (glyph.Length == 1)
                    table.glyphs.TryAdd(glyph[0], value);
                else if (name.Length != 2)
                    table.names[name] = value;
            }
            return table;
        }

        public byte[] Compile(string text)
        {
            var bytes = new List<byte>();
            int quotes = 0;
            for (int i = 0; i < text.Length; i++)
            {
                if (text[i] == '[')
                {
                    int end = text.IndexOf(']', i);
                    if (end < 0)
                        throw new FormatException($"Unclosed [ in \"{text}\"");
                    bytes.AddRange(CompileCode(text.Substring(i + 1, end - i - 1)));
                    i = end;
                }
                else if (text[i] == '"' && quotes++ % 2 == 0)
                {
                    bytes.Add(OpeningQuote);
                }
                else if (glyphs.TryGetValue(text[i], out byte value))
                {
                    bytes.Add(value);
                }
                else
                {
                    throw new FormatException($"No character table entry for '{text[i]}' in \"{text}\"");
                }
            }
            return bytes.ToArray();
        }

        // "[03 10]" is raw bytes, "[PAUSE]" and "[ALPHA]" are named.
        byte[] CompileCode(string code)
        {
            string[] parts = code.Split(' ');
            if (parts[0].Length == 2)
                return parts.Select(part => ParseHexByte(part, code)).ToArray();
            if (parts[0].ToUpperInvariant() == "PAUSE")
                return new[] { PauseCode, PauseArgument };
            if (names.TryGetValue(parts[0], out byte value))
                return new[] { value };
            throw new FormatException($"Unknown control code [{code}]");
        }

        static byte ParseHexByte(string part, string code)
        {
            if (part.Length != 2 || !byte.TryParse(part, NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out byte value))
                throw new FormatException($"Control code [{code}] has \"{part}\", which is not two hex digits");
            return value;
        }
    }
}
