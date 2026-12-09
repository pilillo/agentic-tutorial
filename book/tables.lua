-- Give wide tables column widths, so their cells wrap instead of running off the page.
-- Pipe tables read as GitHub Markdown carry no widths; LaTeX then sets each column as wide as
-- its longest cell. Here each column gets a share of the line in proportion to its text,
-- capped so one long column can't squeeze the others to nothing.

local WIDE = 90     -- characters: a table whose widest row is shorter stays as it is
local CAP = 60      -- characters: longer cells don't claim more width than this
local MIN = 0.08    -- the narrowest a column may get, as a share of the line

local function text_length(cell)
  return utf8.len(pandoc.utils.stringify(cell.contents)) or 0
end

function Table(tbl)
  local n = #tbl.colspecs
  local longest = {}
  for i = 1, n do longest[i] = 3 end
  local widest_row = 0
  local function measure(rows)
    for _, row in ipairs(rows) do
      local total = 0
      for i, cell in ipairs(row.cells) do
        local len = text_length(cell)
        total = total + len
        if i <= n then longest[i] = math.max(longest[i], math.min(len, CAP)) end
      end
      widest_row = math.max(widest_row, total)
    end
  end
  measure(tbl.head.rows)
  for _, body in ipairs(tbl.bodies) do measure(body.body) end
  if widest_row <= WIDE then return nil end

  local sum = 0
  for i = 1, n do sum = sum + longest[i] end
  local shares, total = {}, 0
  for i = 1, n do
    shares[i] = math.max(longest[i] / sum, MIN)
    total = total + shares[i]
  end
  for i = 1, n do
    -- 0.97: leave room for the space LaTeX puts between columns
    tbl.colspecs[i] = {tbl.colspecs[i][1], 0.97 * shares[i] / total}
  end
  return tbl
end
