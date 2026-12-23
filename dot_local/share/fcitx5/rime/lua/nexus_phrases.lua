-- Only explicit templates, no shell commands, clipboard, or network access.
local function phrase(input,seg,env)
    if #input < 3 or #input > 12 or input:sub(1,1) ~= "o" then return end
    local f = io.open(os.getenv("HOME") .. "/.local/state/caelestia/ime-phrases.tsv","r")
    if not f then return end
    local template
    for line in f:lines() do
        local k,v = line:match("^([a-z]+)\t(.+)$")
        if k == input then template = v; break end
    end
    f:close()
    if not template then return end
    local now = os.time()
    local function day(n)
        local t = os.date("*t",now)
        t.day,t.hour,t.isdst=t.day+n,12,nil
        return os.date("%Y-%m-%d",os.time(t))
    end
    local week = {"日","一","二","三","四","五","六"}
    local values = {["日期"]=day(0),["明天"]=day(1),["昨天"]=day(-1),
        ["时间"]=os.date("%H:%M:%S",now),["星期"]="星期"..week[os.date("*t",now).wday]}
    local text = template:gsub("{([^{}]+)}",values)
    local c = Candidate("nexus",seg.start,seg._end,text,"短语")
    c.quality = 100
    yield(c)
end
return phrase
