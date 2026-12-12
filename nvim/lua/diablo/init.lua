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
  -- the panel starts hidden; <leader>dh shows it, a mark in the statusline says he is working
  hidden = true,
  -- put that mark in lualine, or in the plain statusline when there is none
  status = true,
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

local function checkout()
  local chosen = vim.env.DIABLO_REPO_DIR
  if chosen and chosen ~= "" then
    return vim.fn.expand(chosen)
  end
  local source = debug.getinfo(1, "S").source:gsub("^@", "")
  return vim.fn.fnamemodify(source, ":p:h:h:h:h")
end

local function core_bin()
  return M.config.core or find("diablo-core", checkout() .. "/target/release/diablo-core")
end

local function tui_bin()
  return M.config.tui or find("diablo-tui", checkout() .. "/target/release/diablo-tui")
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

local state = { win = nil, buf = nil, running = 0, shown = false, ended = nil, ended_at = 0, frame = 1, timer = nil, busy = {}, queue = {} }

local SPINNER = { "⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏" }
local ENDED_FOR = 5000

-- true while a task runs, for a statusline or a test
function M.busy()
  return state.running > 0
end

-- true while the panel is on screen
function M.shown()
  return state.win ~= nil and vim.api.nvim_win_is_valid(state.win)
end

-- the statusline mark: a spinner while he works, a tick or a cross for a
-- moment after, nothing otherwise
function M.status()
  if state.running > 0 then
    return SPINNER[state.frame] .. " Diablo"
  end
  if state.ended and vim.uv.now() - state.ended_at < ENDED_FOR then
    return (state.ended == 0 and "✓" or "✗") .. " Diablo"
  end
  return ""
end

local function redraw()
  vim.schedule(function()
    pcall(vim.cmd.redrawstatus, { bang = true })
  end)
end

local function tick()
  if state.running > 0 then
    state.frame = state.frame % #SPINNER + 1
    redraw()
    return
  end
  if state.timer then
    state.timer:stop()
    state.timer:close()
    state.timer = nil
  end
  redraw()
end

local function started()
  state.running = state.running + 1
  if not state.timer then
    state.timer = vim.uv.new_timer()
    state.timer:start(0, 100, vim.schedule_wrap(tick))
  end
end

local function ended(code)
  state.running = math.max(0, state.running - 1)
  state.ended, state.ended_at = code, vim.uv.now()
  vim.defer_fn(redraw, ENDED_FOR + 50)
  redraw()
end

-- the panel: a split on the right holding the newest task's buffer
local function panel_width()
  return math.floor(vim.o.columns * M.config.width)
end

local function place(buf, focus)
  local from = vim.api.nvim_get_current_win()
  if not M.shown() then
    vim.cmd("botright vsplit")
    state.win = vim.api.nvim_get_current_win()
    vim.api.nvim_win_set_width(state.win, panel_width())
    local win = state.win
    vim.api.nvim_create_autocmd("WinClosed", {
      pattern = tostring(win),
      once = true,
      callback = function()
        if state.win == win then
          state.win, state.shown = nil, false
        end
      end,
    })
  end
  vim.api.nvim_win_set_buf(state.win, buf)
  local wo = vim.wo[state.win][0]
  wo.number = false
  wo.relativenumber = false
  wo.signcolumn = "no"
  wo.foldcolumn = "0"
  wo.statuscolumn = ""
  vim.api.nvim_win_set_cursor(state.win, { vim.api.nvim_buf_line_count(buf), 0 })
  state.shown = true
  if focus then
    vim.api.nvim_set_current_win(state.win)
  elseif vim.api.nvim_win_is_valid(from) then
    vim.api.nvim_set_current_win(from)
  end
end

function M.hide()
  if M.shown() then
    vim.api.nvim_win_close(state.win, true)
  end
  state.win, state.shown = nil, false
end

function M.show()
  if not (state.buf and vim.api.nvim_buf_is_valid(state.buf)) then
    state.shown = true
    vim.notify("Diablo has nothing to show yet")
    return
  end
  place(state.buf, false)
end

-- <leader>dh: the panel on or off, whatever brain is answering
function M.toggle()
  if M.shown() then
    M.hide()
  elseif not (state.buf and vim.api.nvim_buf_is_valid(state.buf)) and state.shown then
    state.shown = false
    vim.notify("Diablo stays hidden")
  else
    M.show()
  end
end

local function new_buffer()
  local buf = vim.api.nvim_create_buf(false, true)
  -- hidden, not wiped: closing the split or starting the next task must not
  -- kill a task that is still running; the buffer goes once its job is done
  vim.bo[buf].bufhidden = "hide"
  vim.keymap.set("n", "q", M.hide, { buffer = buf, nowait = true, desc = "Hide Diablo" })
  state.buf = buf
  return buf
end

-- drop a finished task's buffer unless it is still on screen
local function forget(buf)
  if vim.api.nvim_buf_is_valid(buf) and #vim.fn.win_findbuf(buf) == 0 then
    vim.api.nvim_buf_delete(buf, { force = true })
  end
end

-- One conversation per project, kept on this box: the core continues the
-- session named in this file, so nothing goes to the hub's chat.
function M.session_file(cwd)
  return vim.fn.stdpath("state") .. "/diablo/projects/" .. vim.fn.sha256(cwd):sub(1, 16) .. ".id"
end

-- Run one task. The prompt goes through a file on stdin, so a long
-- selection never hits the argument size limit.
-- A project runs one task at a time, so two never write its conversation at
-- once; the next waits and starts when the one before it ends.
function M.run(task, cwd)
  if state.busy[cwd] then
    state.queue[cwd] = state.queue[cwd] or {}
    table.insert(state.queue[cwd], task)
    vim.notify("Diablo will run that when he finishes")
    return
  end
  local bin = core_bin()
  if not bin then
    vim.notify("diablo-core not found: build core/ or put it on PATH", vim.log.levels.ERROR)
    return
  end
  vim.cmd("silent! wall")
  local prompt = vim.fn.tempname()
  vim.fn.writefile(vim.split(task, "\n", { plain = true }), prompt)
  local buf = new_buffer()
  if M.shown() or state.shown then
    place(buf, false)
  end
  local job
  local sized = not state.shown
    and vim.api.nvim_open_win(buf, false, {
      relative = "editor",
      row = 0,
      col = 0,
      width = panel_width(),
      height = math.max(vim.o.lines - 4, 1),
      hide = true,
      focusable = false,
      style = "minimal",
    })
  local ok, err = pcall(vim.api.nvim_win_call, sized or state.win, function()
    job = vim.fn.jobstart({
      "sh",
      "-c",
      'exec "$0" run - --cwd "$1" --session-file "$3" < "$2"',
      bin,
      cwd,
      prompt,
      M.session_file(cwd),
    }, {
      term = true,
      cwd = cwd,
      on_exit = function(_, code)
        ended(code)
        state.busy[cwd] = nil
        vim.schedule(function()
          vim.fn.delete(prompt)
          if buf ~= state.buf then
            forget(buf)
          end
          vim.cmd("checktime")
          if code ~= 0 then
            vim.notify("Diablo stopped with code " .. code, vim.log.levels.WARN)
          end
          local waiting = state.queue[cwd]
          if waiting and #waiting > 0 then
            M.run(table.remove(waiting, 1), cwd)
          end
        end)
      end,
    })
  end)
  if sized and vim.api.nvim_win_is_valid(sized) then
    vim.api.nvim_win_close(sized, true)
  end
  if not ok or not job or job <= 0 then
    vim.fn.delete(prompt)
    vim.notify("Diablo could not start" .. (ok and "" or ": " .. tostring(err)), vim.log.levels.ERROR)
    return
  end
  state.busy[cwd] = true
  started()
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
  local buf = new_buffer()
  place(buf, true)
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

local attached = false

-- the mark goes into lualine once it is up, else into the plain statusline
function M.attach_status(tries)
  if attached or not M.config.status then
    return
  end
  local lualine = package.loaded["lualine"]
  if lualine and lualine.get_config then
    local config = lualine.get_config()
    config.sections = config.sections or {}
    config.sections.lualine_x = config.sections.lualine_x or {}
    table.insert(config.sections.lualine_x, 1, {
      M.status,
      cond = function()
        return M.status() ~= ""
      end,
    })
    lualine.setup(config)
    attached = true
    return
  end
  if (tries or 0) < 20 then
    vim.defer_fn(function()
      M.attach_status((tries or 0) + 1)
    end, 100)
    return
  end
  if vim.o.statusline == "" then
    vim.o.statusline = "%<%f %h%m%r%=%{v:lua.require'diablo'.status()}  %-14.(%l,%c%V%) %P"
  end
  attached = true
end

function M.setup(opts)
  M.config = vim.tbl_extend("force", M.config, opts or {})
  vim.api.nvim_create_user_command("Diablo", function(cmd)
    M.ask(cmd)
  end, { nargs = "*", range = true, desc = "Give Diablo a task about this file or selection" })
  vim.api.nvim_create_user_command("DiabloOpen", M.open, { desc = "Open the Diablo agent beside this file" })
  vim.api.nvim_create_user_command("DiabloToggle", M.toggle, { desc = "Show or hide the Diablo panel" })
  state.shown = not M.config.hidden
  if vim.v.vim_did_enter == 1 then
    M.attach_status()
  else
    vim.api.nvim_create_autocmd("VimEnter", { once = true, callback = function()
      M.attach_status()
    end })
  end
  if M.config.keys then
    vim.keymap.set("n", "<leader>dd", function()
      M.ask({})
    end, { desc = "Diablo: task about this file" })
    vim.keymap.set("x", "<leader>dd", ":Diablo<CR>", { desc = "Diablo: task about the selection", silent = true })
    vim.keymap.set("n", "<leader>do", M.open, { desc = "Diablo: open the agent" })
    vim.keymap.set("n", "<leader>dh", M.toggle, { desc = "Diablo: show or hide the panel" })
  end
end

return M
