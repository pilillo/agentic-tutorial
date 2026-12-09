-- Inline code (paths, dotted names) may break after . _ / - so it doesn't run into the
-- margin or the next table column. LaTeX can't break inside \texttt on its own.

local ESCAPES = {
  ["\\"] = "\\textbackslash{}", ["{"] = "\\{", ["}"] = "\\}", ["$"] = "\\$", ["&"] = "\\&",
  ["#"] = "\\#", ["^"] = "\\textasciicircum{}", ["_"] = "\\_", ["%"] = "\\%",
  ["~"] = "\\textasciitilde{}",
}
local BREAK_AFTER = { ["."] = true, ["_"] = true, ["/"] = true, ["-"] = true }

function Code(code)
  if not FORMAT:match("latex") then return nil end
  local out = {}
  for _, ch in utf8.codes(code.text) do
    local c = utf8.char(ch)
    out[#out + 1] = ESCAPES[c] or c
    if BREAK_AFTER[c] then out[#out + 1] = "\\allowbreak{}" end
  end
  return pandoc.RawInline("latex", "\\texttt{" .. table.concat(out) .. "}")
end


-- Code blocks without a language (text output, transcripts) get the same shaded box as
-- highlighted code: pandoc only shades the blocks it highlights.
function CodeBlock(block)
  if not FORMAT:match("latex") then return nil end
  local lang = block.classes[1]
  if lang and lang ~= "text" then return nil end
  return pandoc.RawBlock("latex", "\\begin{Shaded}\n\\begin{verbatim}\n" .. block.text .. "\n\\end{verbatim}\n\\end{Shaded}")
end
