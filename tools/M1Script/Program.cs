using System;
using System.Collections.Generic;
using System.IO;

namespace M1Script
{
    // Rewrites MOTHER 1's main script in a ROM that already has Tomato's MOTHER 1 patch applied.
    class Program
    {
        const int PointerTable = 0xF27A90;
        const int PointerCount = 0x87C;
        const int TextStart = 0xF7EA00;
        const int TomatoTextEnd = 0xF92320;
        const int TextLimit = 0xFE0000; // the ARM code stub starts here
        const uint RomBase = 0x08000000;

        static int Main(string[] args)
        {
            bool inPlaceOnly = args.Length == 4 && args[3] == "--in-place-only";
            if (args.Length != 3 && !inPlaceOnly)
            {
                Console.WriteLine("Usage: M1Script <rom> <script> <char table> [--in-place-only]");
                return -1;
            }

            try
            {
                byte[] rom = File.ReadAllBytes(args[0]);
                if (rom.Length < TextLimit)
                    throw new InvalidOperationException($"{args[0]} is {rom.Length} bytes, too short for MOTHER 1's script (it needs 0x{TextLimit:X})");
                ScriptFile script = ScriptFile.Load(args[1]);
                CharTable table = CharTable.Load(args[2]);

                // The MOTHER edition keeps Tomato's script and only patches strings in place, so it asks for that by name;
                // an empty script for the other edition still fails on its missing slots.
                if (inPlaceOnly && (script.Entries.Count > 0 || script.InPlace.Count == 0))
                    throw new InvalidOperationException($"{args[1]} must hold only in-place lines when --in-place-only is given");
                int textEnd = inPlaceOnly ? TextStart : InsertEntries(rom, script, table);
                foreach (var item in script.InPlace)
                    InsertInPlace(rom, item.Key, Compile(table, item.Value, $"The string at 0x{item.Key:X6}"));

                File.WriteAllBytes(args[0], rom);
                Console.WriteLine(inPlaceOnly
                    ? $"Kept Tomato's script and wrote {script.InPlace.Count} in-place strings"
                    : $"Inserted {script.Entries.Count} script entries up to 0x{textEnd:X} and {script.InPlace.Count} in-place strings");
                return 0;
            }
            catch (Exception e) when (e is FormatException || e is OverflowException || e is ArgumentException || e is InvalidOperationException ||
                                      e is IOException || e is UnauthorizedAccessException)
            {
                Console.WriteLine($"Error: {e.Message}");
                return -1;
            }
        }

        // Entries are packed from TextStart in slot order. A slot the script leaves out or blanks keeps its old
        // pointer, so none of those may point into Tomato's erased text.
        static int InsertEntries(byte[] rom, ScriptFile script, CharTable table)
        {
            for (int i = TextStart; i < TomatoTextEnd; i++)
                rom[i] = 0xFF;

            var written = new HashSet<int>();
            int cursor = TextStart;
            foreach (var entry in script.Entries)
            {
                byte[] bytes = Compile(table, entry.Value, $"Slot {entry.Key:X3}");
                if (bytes.Length == 0)
                    continue;
                if (entry.Key >= PointerCount)
                    throw new InvalidOperationException($"Slot {entry.Key:X3} is past the last slot, {PointerCount - 1:X3}");
                if (cursor + bytes.Length + 1 > TextLimit)
                    throw new InvalidOperationException($"The script does not fit: slot {entry.Key:X3} ends past 0x{TextLimit:X}");

                uint pointer = RomBase + (uint)cursor;
                WritePointer(rom, entry.Key, pointer);
                written.Add(entry.Key);
                Array.Copy(bytes, 0, rom, cursor, bytes.Length);
                rom[cursor + bytes.Length] = 0;
                cursor += bytes.Length + 1;
            }

            for (int slot = 0; slot < PointerCount; slot++)
            {
                // The patch maker's blank ROMs keep 0x00 or 0xFF in a pointer's top byte, so only the low 24 bits are tested.
                uint pointer = BitConverter.ToUInt32(rom, PointerTable + 4 * slot) & 0x00FFFFFF;
                bool inText = pointer >= TextStart && pointer < TomatoTextEnd;
                if (inText && !written.Contains(slot))
                    throw new InvalidOperationException($"Slot {slot:X3} is missing or empty in the script, but the ROM had text for it");
            }
            return cursor;
        }

        // An in-place string may replace the old string and the blank bytes after its terminator. The patch maker builds
        // on a ROM of zeros and one of 0xFF, so blank means either.
        static void InsertInPlace(byte[] rom, int address, byte[] bytes)
        {
            if (bytes.Length == 0)
                throw new InvalidOperationException($"The string at 0x{address:X6} is empty");
            if (address >= rom.Length)
                throw new InvalidOperationException($"The string at 0x{address:X6} is past the end of the ROM");

            int terminator = Array.IndexOf(rom, (byte)0, address);
            int end = terminator < 0 ? rom.Length : terminator + 1;
            while (end < rom.Length && (rom[end] == 0x00 || rom[end] == 0xFF))
                end++;

            if (address + bytes.Length > end)
                throw new InvalidOperationException($"The string at 0x{address:X6} is {bytes.Length} bytes, but the old text leaves room for {end - address}");
            // Without [END] the text must end where the old text did, or it would run into the next string.
            if (bytes[bytes.Length - 1] != 0 && (address + bytes.Length >= rom.Length || rom[address + bytes.Length] != 0))
                throw new InvalidOperationException($"The string at 0x{address:X6} must end with [END] or stop at the old text's terminator");
            Array.Copy(bytes, 0, rom, address, bytes.Length);
        }

        static byte[] Compile(CharTable table, string text, string where)
        {
            try
            {
                return table.Compile(text);
            }
            catch (FormatException e)
            {
                throw new FormatException($"{where}: {e.Message}");
            }
        }

        static void WritePointer(byte[] rom, int slot, uint pointer)
        {
            Array.Copy(BitConverter.GetBytes(pointer), 0, rom, PointerTable + 4 * slot, 4);
        }
    }
}
