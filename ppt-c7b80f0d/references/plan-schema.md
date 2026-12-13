# slides_plan.json 页计划 Schema（Agent 写这份，脚本照着生成 PPT）

顶层：`{ "deck_title": string, "slides": [ slide, ... ] }`

## slide 公共字段
| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `kind` | string | 是 | `title` / `section` / `content` / `figure` / `conclusion` / `references` / `thank_you` |
| `title` | string | 是 | 页标题（一个主张，不是章节名复读） |
| `bullets` | list | 否 | `[{ "text": string, "source": locator|null }, ...]` |
| `notes` | string | 否 | 讲稿：过渡、强调点、被追问时的补充证据（不复读页面） |
| `transition` | string | 否 | 嘴上过渡到下一页的一句话 |
| `claim` | string | 否 | 仅 `content`/`conclusion`：本页一句话主张 |
| `figure` | string | 否 | 仅 `figure`：真实图编号，如 `"Figure 2"` |

## source locator（证据定位）
四选一，精确→粗：
- `{"kind":"figure","number":2}`
- `{"kind":"table","number":1}`
- `{"kind":"section","heading":"3 Results"}`
- `{"kind":"paragraph","index":N}`
- `null`：仅允许用在 `title`（作者）、`references`（文献表）、`section`（分隔页）

## 完整最小示例
```json
{
  "deck_title": "GridFormer：长程气象预报的网格注意力 Transformer",
  "slides": [
    {"kind":"title","title":"GridFormer：长程气象预报的网格注意力 Transformer",
     "bullets":[{"text":"Jian Li, Ming Chen, Wei Zhang","source":null}],
     "notes":"沿问题→方法→结果→结论主线。","transition":"先看问题。"},
    {"kind":"section","title":"问题：全注意力代价高、7 天后退化","bullets":[],
     "notes":"…","transition":"…"},
    {"kind":"content","title":"背景与问题",
     "claim":"一句话主张",
     "bullets":[
       {"text":"…","source":{"kind":"section","heading":"1 Introduction"}},
       {"text":"…","source":{"kind":"section","heading":"1 Introduction"}}
     ],
     "notes":"…","transition":"…"},
    {"kind":"figure","title":"Figure 1","figure":"Figure 1",
     "bullets":[{"text":"图注…","source":{"kind":"figure","number":1}}],"notes":"…"},
    {"kind":"content","title":"结果：10 天 RMSE 降 17.3%",
     "claim":"…",
     "bullets":[
       {"text":"10 天 RMSE 421.7，IFS 509.8、FourCastNet 459.4","source":{"kind":"section","heading":"3.1 Main comparison"}},
       {"text":"比 IFS 降 17.3%、比 FourCastNet 降 8.2%","source":{"kind":"table","number":2}}
     ],
     "notes":"逐条报数，未改写单位。","transition":"…"},
    {"kind":"conclusion","title":"结论",
     "claim":"…",
     "bullets":[{"text":"…","source":{"kind":"section","heading":"5 Conclusion"}}],
     "notes":"…","transition":"谢谢。"},
    {"kind":"references","title":"参考文献",
     "bullets":[{"text":"[1] …","source":null}],"notes":""}
  ]
}
```
完整例子见 `examples/slides_plan.example.json`（10 页，全部通过核验）。