-- zh2en.tsv is sorted by UTF-8 bytes. Keep a single string instead of
-- allocating two Lua strings and a table entry for every dictionary row.
local data
local function lookup(word)
    if not data then
        local f = io.open(rime_api.get_user_data_dir() .. "/lua/zh2en.tsv", "rb")
        if not f then data = ""; return end
        data = f:read("*a") or ""
        f:close()
    end
    local lo, hi = 1, #data + 1
    while lo < hi do
        local mid = (lo + hi) // 2
        local start = mid == lo and lo or (data:find("\n",mid,true) or #data) + 1
        if start >= hi then start = lo end
        local endrow = data:find("\n",start,true) or #data + 1
        local tab = data:find("\t",start,true)
        if not tab or tab >= endrow then return end
        local key = data:sub(start,tab-1)
        if key == word then return data:sub(tab+1,endrow-1) end
        local i = 1
        while key:byte(i) and key:byte(i) == word:byte(i) do i = i+1 end
        if (key:byte(i) or -1) < (word:byte(i) or -1) then lo = endrow + 1
        else hi = start end
    end
end

local function filter(input,env)
    if not env.engine.context:get_option("zh2en") then
        for c in input:iter() do yield(c) end
        return
    end
    for c in input:iter() do
        local t = lookup(c.text)
        if t then
            local g = c:get_genuine()
            local note = g.comment or ""
            if note:sub(-#t) ~= t then g.comment = note == "" and t or note .. " " .. t end
        end
        yield(c)
    end
end
return {func=filter}
