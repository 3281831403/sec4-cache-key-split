缓存键没把查询参数算进去，攻击者用一个带参数的请求把别人的页面写进了缓存，所有访客看到的都是他的内容：缓存键必须包含所有影响响应的参数，参数顺序与编码必须归一，不应缓存的响应必须显式跳过，键必须按主机与路径分段，不得因头部差异产生同一键，批量处理时每个请求独立判定，任何一个请求的结果都不得影响其他请求。

## 不变量

不同响应内容永远不会共享同一键。

带凭证的请求不会被写入共享缓存。

## 字段表

| 字段 | 取值 |
| --- | --- |
| 所属领域 | 安全 |
| 子方向 | 缓存与边缘分发 |
| 任务类型 | Bugfix |
| 语言/框架 | Python 3, pytest |
| 环境可复现等级 | 无外部依赖 |

## 数据约定

请求是普通字典，可以带 method、host、path、query 和 headers 字段。host 也可以只放在 headers 的 Host 里，两者同时出现时以顶层 host 为准。path 以斜杠开头，且不含查询串。

响应是普通字典，包含 status 与 headers 两个字段。

策略是普通字典，包含 query_params、vary、allow_credentials、prefix 和 shared。

query_params 取星号表示全部查询参数都参与键，给出数组时只有列出的参数参与键，字段缺省时按全部参数处理。

vary 列出必须参与键的请求头名称，同名头部按名字排序后进入键，缺省表示没有需要参与键的头部。

query 段按参数名再按参数值排序；参数名与参数值先按表单规则解码，再按 RFC 3986 未保留字符集重新编码，十六进制字母大写，名字与值之间保留一个等号，没有值的参数补一个空值。

可缓存的响应状态为 200、203、204、206、300、301、308、404、410，且响应不得带 no-store、private、Set-Cookie，也不得带星号 Vary。

check_credentials 在请求不带 Cookie、Authorization、Proxy-Authorization 或 X-Api-Key 时返回 True，否则返回 False。

check_vary 在响应的 Vary 为空或全部是合法字段名时返回 True，出现星号或非法字段名时返回 False。

validate_policy 返回问题列表，分别针对未声明 query_params、未声明 vary 以及 allow_credentials 为真。

key_batch 返回 results，每项含 index、key 和 store，key 与 store 都按该请求单独计算。

## 运行

python -m pytest tests -q