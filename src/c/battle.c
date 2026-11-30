#include "window.h"
#include "battle.h"
#include "number-selector.h"
#include "locs.h"

//Prints enemy target window
void printTargetOfAttack(short a, short target)
{
    WINDOW *window = getWindow(3);
    m2_setupwindow(window, 0x9, 0x3, 0x14, 0x2);
    initWindow_buffer(window, NULL, 0);
    printstr_buffer(window, m12_battle_commands_str11, 0, 0, false); //To 
    if(target != -1)
    {
        printstr_hlight_buffer(window, m12_battle_commands_str14, 8, 0, false);// " "
        short *pointer = (short*)(0x20248E0 + 0x83E);
        byte *pointer2 = (byte*)(pointer);
        short value = *pointer;
        m2_setupbattlename((a * value) + target + 1);
        byte* str = ((*((byte**)0x3005220)) + 0x4C0);
        printstr_buffer(window, str, 2, 0, false);
        if(a != 0)
            pointer2 += 0x2E;
        else
            pointer2 += 0x26;
        byte val = *(pointer2 + target);
        unsigned short ailmentTile = ailmentTileSetup((byte*)(0x2020CCF + (val * 0x94)), 0);
        if(ailmentTile > 1)
        {
            map_tile(ailmentTile, window->window_x + 0x13, window->window_y);
            map_tile(ailmentTile + 0x20, window->window_x + 0x13, window->window_y + 1);
        }
        else
        {
            map_tile(0x1FF, window->window_x + 0x13, window->window_y);
            map_tile(0x1FF, window->window_x + 0x13, window->window_y + 1);
        }
    }
    else
    {
        if(a == 0) //a is the row here
            printstr_buffer(window, m12_battle_commands_str12, 2, 0, false); //the Front Row
        else
            printstr_buffer(window, m12_battle_commands_str13, 2, 0, false); //the Back Row
    }
}

void printBattleMenu(byte validXs, byte validYs, byte highlighted)
{
    unsigned short* drawValue = (unsigned short*)0x2025122;
    byte *str;
    WINDOW* window = getWindow(0);
    short character = *active_window_party_member;
    byte* afflictions = (byte*)(0x3001D54 + character * 0x6C + 0x40);
    int goodsWidth = window->window_width > 10 ? 5 : 4; //Jeff's window is 10 wide: its right border is the fifth tile
    if(validXs & 1)
    {
        if(validYs & 1)
        {
            print_blankstr_buffer(2,1,5,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
            if((*drawValue) == 2)
            {
                print_blankstr_buffer(7,1,goodsWidth,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
                str = m12_battle_commands_str10; //Do Nothing
            }
            else if((*drawValue) == 1)
                str = m12_battle_commands_str6; //Shoot
            else
                str = m12_battle_commands_str0; //Bash
            printstr_hlight_buffer(window, str, 1, 0, highlighted & 1);
        }
        
        if(validYs & 2)
        {
            print_blankstr_buffer(2,3,5,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
            if(character == 2)
                printstr_hlight_buffer(window, m12_battle_commands_str7, 1, 1, highlighted & 2); //Spy
            else if(afflictions[4] == 0) //Can't concentrate hides PSI
                printstr_hlight_buffer(window, m12_battle_commands_str3, 1, 1, highlighted & 2); //PSI
        }
    }
    
    if(validXs & 2)
    {
        if(validYs & 1)
        {
            if((*drawValue) != 2)
            {
                print_blankstr_buffer(7,1,goodsWidth,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
                printstr_hlight_buffer(window, m12_battle_commands_str1, 6, 0, highlighted & 4); //Goods
            }
        }
        
        if(validYs & 2)
        {
            print_blankstr_buffer(7,3,goodsWidth,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
            if((*drawValue) != 2)
            {
                printstr_hlight_buffer(window, m12_battle_commands_str4, 6, 1, highlighted & 8); //Defend
            }
        }
    }

    if(validXs & 4)
    {
        //The window is 10 wide without a third column, 17 with one command there (Auto Fight, Pray or Mirror) and 22 with two
        bool hasOwnCommand = character == 1 || character == 3;
        bool hasAutoFight = window->window_width > (hasOwnCommand ? 17 : 10);
        byte autoFightX = hasOwnCommand ? 16 : 11;
        int blankWidth = window->window_width - 11;

        if(validYs & 1)
        {
            if(blankWidth > 0)
                print_blankstr_buffer(12,1,blankWidth,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
            if(character == 1)
                printstr_hlight_buffer(window, m12_battle_commands_str5, 11, 0, false); //Pray
            else if(character == 3)
                printstr_hlight_buffer(window, m12_battle_commands_str9, 11, 0, false); //Mirror
            if(hasAutoFight)
                printstr_hlight_buffer(window, m12_battle_commands_str2, autoFightX, 0, false); //Auto Fight
        }

        if(validYs & 2)
        {
            if(blankWidth > 0)
                print_blankstr_buffer(12,3,blankWidth,(byte*)(OVERWORLD_BUFFER - ((*tile_offset) * TILESET_OFFSET_BUFFER_MULTIPLIER)));
            if(hasAutoFight)
                printstr_hlight_buffer(window, m12_battle_commands_str8, autoFightX, 1, false); //Run Away
        }
    }
}