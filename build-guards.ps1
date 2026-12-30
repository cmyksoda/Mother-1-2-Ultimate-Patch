# Checks that stop the build when the ROM would come out wrong and no tool says so. armips lets the later of two
# overlapping writes win in silence, so the build lists every write it makes and compares them.

# MOTHER 2's own data ends here; above it lies free ROM and MOTHER 1. A file may replace its own earlier patch of the
# game's bytes (below this address), but free ROM has one writer per byte.
$free_rom_start = 0xB2BB08

# Blocks that one file places and others patch on purpose (ROM offsets); a later write may land inside one as a patch.
$intended_layers =
    @{ Start = 0xB2C000; End = 0xB7C8E8 },  # the moved graphics table (m2-hack.asm), patched by the tileset and localize files
    @{ Start = 0xBB05D8; End = 0xBB068C },  # the title text parameters (m2-hack.asm), whose pointers it patches in place
    @{ Start = 0x74D4BC; End = 0x74EA7C },  # the Runaway Five sprites (m2-localize.asm), retouched by m2-eb-sprites.asm
    @{ Start = 0x8906A0; End = 0x8912A0 },  # the Chaos Theater photo tiles (m2-localize.asm), retouched by m2-eb-sprites.asm
    @{ Start = 0xD80000; End = 0xD80000 + (Get-Item "$data_dir/m2-music-channels.bin").Length },  # the converted songs (m2-music-channels.asm), whose levels and headers m2-music-tracks.asm changes
    @{ Start = 0xB0F424; End = 0xB13424 }   # the emptied font 2 (m2-hack.asm), under the checkerboard table's tail

# The stereo code (src/m2-stereo.asm) copies MOTHER 1's mixer from here at run time.
$m1_mixer_start = 0xF12D08
$m1_mixer_size  = 0x3A4

# armips -temp prints one line per command: its address, the command, then "; file line N".
$temp_line_regex = [regex]'^(?<address>[0-9A-F]{8}) (?<code>.*?)\s*; (?<file>.+) line (?<line>\d+)$'

$write_count = 0

# Late writes are made after armips has run, so they replace whatever armips put there.
Function New-Write([int]$start, [int]$end, [string]$file, [int]$line, [switch]$late)
{
    $script:write_count++
    [PSCustomObject]@{ Start = $start; End = $end; File = $file; Line = $line; Late = [bool]$late; Order = $script:write_count }
}

# A command writes from its own address up to the next command's, and .org shows the address it jumps from.
Function Get-ArmipsWrites([string]$temp_file)
{
    $root = (Get-Location).Path.Replace("\", "/") + "/"
    $moves_only = ".org", ".orga", ".headersize", ".skip", ".open", ".create", ".close"

    $commands = [System.Collections.Generic.List[object]]::new()
    foreach ($text in [IO.File]::ReadLines($temp_file))
    {
        $match = $temp_line_regex.Match($text)
        if (-not $match.Success)
        {
            if ($text -match "^[0-9A-F]{8} ")
            {
                Write-Host "Error: cannot read this line of the armips output $temp_file, so its format may have changed:"
                Write-Host $text
                exit -1
            }
            continue
        }

        $address = [Convert]::ToUInt32($match.Groups["address"].Value, 16)
        $word = $match.Groups["code"].Value.Trim().Split(" ")[0]
        if ($address -eq 0xFFFFFFFFL -or $word.EndsWith(":")) { continue }
        if ($address -lt 0x8000000 -or $address -ge 0xA000000)
        {
            Write-Host "Error: the armips output $temp_file has '$word' at 0x$($address.ToString('X')), outside the ROM."
            exit -1
        }

        $file = $match.Groups["file"].Value.Replace("\", "/")
        if ($file.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { $file = $file.Substring($root.Length) }
        $commands.Add([PSCustomObject]@{
            Address = [int]($address - 0x8000000); Word = $word; File = $file; Line = [int]$match.Groups["line"].Value })
    }
    if ($commands.Count -eq 0)
    {
        Write-Host "Error: no ROM commands found in the armips output $temp_file, so its format may have changed."
        exit -1
    }
    if ($commands[$commands.Count - 1].Word -notin $moves_only)
    {
        Write-Host "Error: the armips output $temp_file ends with a write that no .close follows, so its length is unknown."
        exit -1
    }

    for ($i = 0; $i -lt $commands.Count - 1; $i++)
    {
        $command = $commands[$i]
        $end = $commands[$i + 1].Address
        if ($command.Word -notin $moves_only -and $end -gt $command.Address)
        {
            New-Write $command.Address $end $command.File $command.Line
        }
    }
}

Function Format-Write($write)
{
    $where = if ($write.Line -gt 0) { "$($write.File) line $($write.Line)" } else { $write.File }
    "{0} (0x{1:X}-0x{2:X})" -f $where, $write.Start, ($write.End - 1)
}

# A patch is intended when the first write placed a whole listed block, or when one file replaces its own earlier write.
Function Test-IntendedOverlap($first, $later, [int]$start, [int]$end)
{
    if ($first.Late -or $later.Late) { return $false }
    $replaces = $later.Start -le $first.Start -and $later.End -ge $first.End
    if ($first.File -eq $later.File -and $end -le $free_rom_start -and $replaces) { return $true }
    return [bool]($intended_layers | Where-Object {
        $first.Start -eq $_.Start -and $first.End -eq $_.End -and $start -ge $_.Start -and $end -le $_.End })
}

# Every byte may have one writer, except where Test-IntendedOverlap says the later write is a patch on the first.
Function Assert-NoOverlappingWrites($writes)
{
    $problems = @()
    $hint = $false
    $active = @()
    foreach ($write in ($writes | Sort-Object Start, Order))
    {
        $active = @($active | Where-Object { $_.End -gt $write.Start })
        foreach ($other in $active)
        {
            if ($other.Late -and $write.Late) { continue }
            $first, $later = if ($other.Order -lt $write.Order) { $other, $write } else { $write, $other }
            $start = [Math]::Max($first.Start, $later.Start)
            $end = [Math]::Min($first.End, $later.End)
            if (Test-IntendedOverlap $first $later $start $end) { continue }

            if (-not ($first.Late -or $later.Late)) { $hint = $true }
            $problems += "Error: two writes to ROM 0x$($start.ToString('X'))-0x$(($end - 1).ToString('X')) overlap:`n" +
                "  $(Format-Write $first), first`n" +
                "  $(Format-Write $later), later, so it wins"
        }
        $active += $write
    }

    if ($problems.Count -gt 0)
    {
        $problems | Select-Object -First 10 | ForEach-Object { Write-Host $_ }
        if ($problems.Count -gt 10) { Write-Host "...and $($problems.Count - 10) more overlaps" }
        Write-Host "armips accepts overlapping writes without a word."
        if ($hint)
        {
            Write-Host "If a later write is meant to patch a block that the first one placed whole,"
            Write-Host "list that block in `$intended_layers in build-guards.ps1."
        }
        exit -1
    }
    "Checked $($writes.Count) writes: no unintended overlaps"
}

# M1Script runs after armips and rewrites MOTHER 1's script text; it must not touch a byte armips placed.
Function Assert-ArmipsBytesKept($writes, [byte[]]$before, [byte[]]$after)
{
    foreach ($write in ($writes | Where-Object { -not $_.Late }))
    {
        for ($i = $write.Start; $i -lt $write.End; $i++)
        {
            if ($before[$i] -ne $after[$i])
            {
                Write-Host "Error: M1Script changed ROM 0x$($i.ToString('X')), which $(Format-Write $write) wrote."
                Write-Host "M1Script owns MOTHER 1's script pointer table and text; move the other data out of its region."
                exit -1
            }
        }
    }
}

Function Get-RomRangeHash([string]$rom_file, [int]$start, [int]$size)
{
    $bytes = [byte[]]::new($size)
    $stream = [IO.File]::OpenRead($rom_file)
    try
    {
        $stream.Position = $start
        [void]$stream.Read($bytes, 0, $size)
    }
    finally { $stream.Dispose() }
    [BitConverter]::ToString([Security.Cryptography.SHA1]::Create().ComputeHash($bytes)).Replace("-", "")
}

# Comparing with the input ROM also works for the patch builds, whose input is blank.
Function Assert-M1MixerUnchanged([string]$input_rom, [string]$output_rom, $writes)
{
    $expected = Get-RomRangeHash $input_rom $m1_mixer_start $m1_mixer_size
    $actual = Get-RomRangeHash $output_rom $m1_mixer_start $m1_mixer_size
    if ($actual -ne $expected)
    {
        $mixer_end = $m1_mixer_start + $m1_mixer_size
        $writers = @($writes | Where-Object { $_.Start -lt $mixer_end -and $_.End -gt $m1_mixer_start })
        Write-Host ("Error: MOTHER 1's mixer (0x{0:X} bytes at 0x{1:X}) was changed. SHA-1 was {2} and is {3}." -f
            $m1_mixer_size, $m1_mixer_start, $expected, $actual)
        Write-Host "src/m2-stereo.asm copies these bytes at run time, so nothing may write there."
        if ($writers.Count -gt 0) { $writers | ForEach-Object { Write-Host "  written by $(Format-Write $_)" } }
        else { Write-Host "Neither armips, Tomato's patch nor the C code wrote there, so check M1Script's @ADDRESS lines." }
        exit -1
    }
}
