#==============================================================================
# Muarrib RTL (added by Muarrib, gone when the arabization is removed)
# RGSS3 draws text from the left. Lines with Arabic (already shaped and in visual
# order) start from the right edge instead:
#  - text drawn one character at a time (messages, help, choices): at the start
#    of each line, the line is measured and moved to the right edge
#  - text drawn whole (menus, lists): left alignment becomes right alignment
#==============================================================================
module MuarribRTL
  ARABIC = /[؀-ۿﭐ-﷿ﹰ-﻿]/
  MARGIN = 4

  def self.arabic?(s)
    s.is_a?(String) && !!(s =~ ARABIC)
  end

  # the line as it is drawn: escape codes take no room, an icon about two characters
  def self.plain(line)
    line.gsub(/\e[A-Za-z]+\[\d*\]/) { |m| m[1, 1] == "I" ? "　　" : "" }.gsub(/\e./, "")
  end
end

class Bitmap
  alias muarrib_rtl_draw_text draw_text unless method_defined?(:muarrib_rtl_draw_text)
  def draw_text(*args)
    i = args[0].is_a?(Rect) ? 1 : 4
    s = args[i]
    # one character at a time is a message being written: its line is placed below
    if s.is_a?(String) && s.size > 1 && (args[i + 1] || 0) == 0 && MuarribRTL.arabic?(s)
      args[i + 1] = 2
    end
    muarrib_rtl_draw_text(*args)
  end
end

class Window_Base
  alias muarrib_rtl_process_character process_character unless method_defined?(:muarrib_rtl_process_character)
  def process_character(c, text, pos)
    if pos[:x] == pos[:new_x] && c != "\n"
      line = c + (text[/\A[^\n]*/] || "")
      if MuarribRTL.arabic?(line)
        # measured as it is drawn: one character at a time, each moving on by its own width
        # (the whole line measured at once comes out narrower, and its start ran off the edge)
        w = 0
        MuarribRTL.plain(line).each_char { |ch| w += text_size(ch).width }
        x = contents_width - w - MuarribRTL::MARGIN
        pos[:x] = x if x > pos[:new_x]
      end
    end
    muarrib_rtl_process_character(c, text, pos)
  end
end
