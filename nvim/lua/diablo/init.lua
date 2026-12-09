-- Diablo from inside Neovim: hand him a task about the file or selection in
-- front of you, watch his steps in a side split, and the buffers he changed
-- reload when he is done. He runs through `diablo-core run`, so whatever brain
-- config.toml names is the one that works, the local model included.

local M = {}

M.config = {
  -- the core binary; found on PATH, else in the repo checkout
  core = nil,
  -- the full-screen agent for a longer back and forth
  tui = nil,
  width = 0.4,
  keys = true,
}

local function find(name, fallback)
  if vim.fn.executable(name) == 1 then
    return name
  end
  local path = vim.fn.expand(fallback)
  if vim.fn.executable(path) == 1 then
    return path
  end
end

local function core_bin()
  return M.config.core or find("diablo-core", "~/Projects/diablo/target/release/diablo-core")
end

local function tui_bin()
  return M.config.tui or find("diablo-tui", "~/Projects/diablo/target/release/diablo-tui")
end

-- the project the buffer belongs to: its git root, else the file's folder
local function project_root(buf)
  local root = vim.fs.root(buf, ".git")
  if root then
    return root
  end
  local name = vim.api.nvim_buf_get_name(buf)
  if name ~= "" then
    return vim.fs.dirname(name)
  end
  return vim.fn.getcwd()
end

-- What he needs to know about where you are: the file, the cursor line, and
-- the selected lines when the command came with a range.
function M.context(buf, line1, line2, ranged)
  local name = vim.api.nvim_buf_get_name(buf)
  if name == "" then
    return ""
  end
  local root = project_root(buf)
  local rel = name:sub(1, #root) == root and name:sub(#root + 2) or name
  if not ranged then
    local row = vim.api.nvim_win_get_cursor(0)[1]
    return string.format("File: %s (cursor on line %d)\n", rel, row)
  end
  local lines = vim.api.nvim_buf_get_lines(buf, line1 - 1, line2, false)
  local ft = vim.bo[buf].filetype
  return string.format("File: %s (lines %d-%d selected)\n```%s\n%s\n```\n", rel, line1, line2, ft, table.concat(lines, "\n"))
end

local state = { win = nil, buf = nil, running = 0 }

-- true while a task runs, for a statusline or a test
function M.busy()
  return state.running > 0
end

local function open_split()
  if state.win and vim.api.nvim_win_is_valid(state.win) then
    vim.api.nvim_set_current_win(state.win)
  else
    vim.cmd("botright vsplit")
    state.win = vim.api.nvim_get_current_win()
    vim.api.nvim_win_set_width(state.win, math.floor(vim.o.columns * M.config.width))
  end
  local buf = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_win_set_buf(state.win, buf)
  -- hidden, not wiped: closing the split or starting the next task must not
  -- kill a task that is still running; the buffer goes once its job is done
  vim.bo[buf].bufhidden = "hide"
  vim.keymap.set("n", "q", function()
    if vim.api.nvim_win_is_valid(state.win) then
      vim.api.nvim_win_close(state.win, true)
    end
  end, { buffer = buf, nowait = true, desc = "Close Diablo" })
  state.buf = buf
  return buf
end

-- drop a finished task's buffer unless it is still on screen
local function forget(buf)
  if vim.api.nvim_buf_is_valid(buf) and #vim.fn.win_findbuf(buf) == 0 then
    vim.api.nvim_buf_delete(buf, { force = true })
  end
end

-- Run one task. The prompt goes through a file on stdin, so a long
-- selection never hits the argument size limit.
function M.run(task, cwd)
  local bin = core_bin()
  if not bin then
    vim.notify("diablo-core not found: build core/ or put it on PATH", vim.log.levels.ERROR)
    return
  end
  vim.cmd("silent! wall")
  local prompt = vim.fn.tempname()
  vim.fn.writefile(vim.split(task, "\n", { plain = true }), prompt)
  local from = vim.api.nvim_get_current_win()
  local buf = open_split()
  local job = vim.fn.jobstart({ "sh", "-c", 'exec "$0" run - --cwd "$1" < "$2"', bin, cwd, prompt }, {
    term = true,
    cwd = cwd,
    on_exit = function(_, code)
      state.running = state.running - 1
      vim.schedule(function()
        vim.fn.delete(prompt)
        if buf ~= state.buf then
          forget(buf)
        end
        vim.cmd("checktime")
        if code == 0 then
          vim.notify("Diablo is done")
        else
          vim.notify("Diablo stopped with code " .. code, vim.log.levels.WARN)
        end
      end)
    end,
  })
  if job <= 0 then
    vim.fn.delete(prompt)
    vim.notify("Diablo could not start", vim.log.levels.ERROR)
    return
  end
  state.running = state.running + 1
  vim.cmd("normal! G")
  if vim.api.nvim_win_is_valid(from) then
    vim.api.nvim_set_current_win(from)
  end
end

-- Ask for a task, about the file or the selection, then run it.
function M.ask(opts)
  opts = opts or {}
  local buf = vim.api.nvim_get_current_buf()
  local cwd = project_root(buf)
  local context = M.context(buf, opts.line1 or 0, opts.line2 or 0, opts.range and opts.range > 0)
  local function go(text)
    if not text or vim.trim(text) == "" then
      return
    end
    M.run(context .. text, cwd)
  end
  if opts.args and vim.trim(opts.args) ~= "" then
    go(opts.args)
  else
    vim.ui.input({ prompt = "Diablo: " }, go)
  end
end

-- The full agent in a side split, in this project, for a longer conversation.
function M.open()
  local bin = tui_bin()
  if not bin then
    vim.notify("diablo-tui not found: build tui/ or put it on PATH", vim.log.levels.ERROR)
    return
  end
  local cwd = project_root(vim.api.nvim_get_current_buf())
  open_split()
  vim.fn.jobstart({ bin }, {
    term = true,
    cwd = cwd,
    on_exit = function()
      vim.schedule(function()
        vim.cmd("checktime")
      end)
    end,
  })
  vim.cmd("startinsert")
end

function M.setup(opts)
  M.config = vim.tbl_extend("force", M.config, opts or {})
  vim.api.nvim_create_user_command("Diablo", function(cmd)
    M.ask(cmd)
  end, { nargs = "*", range = true, desc = "Give Diablo a task about this file or selection" })
  vim.api.nvim_create_user_command("DiabloOpen", M.open, { desc = "Open the Diablo agent beside this file" })
  if M.config.keys then
    vim.keymap.set("n", "<leader>dd", function()
      M.ask({})
    end, { desc = "Diablo: task about this file" })
    vim.keymap.set("x", "<leader>dd", ":Diablo<CR>", { desc = "Diablo: task about the selection", silent = true })
    vim.keymap.set("n", "<leader>do", M.open, { desc = "Diablo: open the agent" })
  end
end

return M
