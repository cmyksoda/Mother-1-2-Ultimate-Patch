using System;
using System.Collections.Generic;
using System.Text;

namespace ScriptTool
{
    static class PreProcessStrings
    {
        private static string date_command_str = "\\date";
        // SOURCE_DATE_EPOCH makes builds reproducible, so a build can be checked byte for byte.
        private static DateTime currentTime = Environment.GetEnvironmentVariable("SOURCE_DATE_EPOCH") is string epoch
            ? DateTimeOffset.FromUnixTimeSeconds(long.Parse(epoch)).UtcDateTime
            : DateTime.UtcNow;

        public static string PrepareMainText(string m12Strings)
        {
            string result = m12Strings.Replace(date_command_str, currentTime.ToString());
            return result;
        }
    }
}
