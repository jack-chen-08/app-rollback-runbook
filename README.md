# 应用版本回滚预案（15 分钟内恢复到上一稳定版本）

面向「会员空间平台」应用层的回滚预案交付集：**从决定回滚到服务恢复 ≤ 15 分钟**，含 4 类可量化触发条件、6 步带命令的回滚步骤、发布记录两栏 CI 强制校验、以及区分「含 / 不含数据库迁移」两条分支的决策流程图。

## 交付清单

| 文件 | 内容 |
|:--|:--|
| `docs/应用回滚预案.md` / `.pdf` | 主文档（10 页 PDF，与 Markdown 同源）：触发条件、决策与通知、前置要求、S1–S6 步骤、数据库分支、回滚后动作 |
| `docs/回滚决策流程图.png` / `.drawio` / `.svg` | 决策流程图，含迁移 / 不含迁移双分支各自着色；drawio 可编辑 |
| `docs/命令清单.md` | 纯命令版，可直接粘贴执行（每步含判据与失败处置） |
| `docs/步骤速查表.md` | AC2 一页版：步骤 / 角色 / 秒数 / 单行命令 / 判据，六行一表看完 |
| `docs/依赖权限与复现证据.md` | 7 项依赖与访问权限、8 类边界情况处置、8 条复现命令与期望输出 |
| `docs/计时记录表模板.csv` | 逐步骤计时表，6 步计划耗时合计 840 秒（14 分钟），距 15 分钟硬顶留 60 秒缓冲 |
| `docs/发布记录模板.yaml` / `.md` | 发布记录模板：`rollback_target_version` 与 `contains_irreversible_db_migration` 两栏必填 |
| `docs/复盘模板.md` | 2 个工作日内提交的复盘报告模板 |
| `docs/验收对照表.md` | AC1–AC4 → 交付物 → 复跑命令 的对照 |
| `scripts/pre_release_check.sh` / `.py` | CI 闸门：缺栏、类型错、`latest`、true 却无预案引用，均非 0 退出 |
| `scripts/smoke_rollback.sh` | 冒烟：登录 / 工作台会员列表 / 小程序端会员查询，3 条 |
| `scripts/rehearse.py` | 六步编排本地演练（stub 环境，不连真集群）：正常路径 + 注入失败路径，退出码 0 / 7 |
| `scripts/gen_flowchart.py` | 流程图生成器（PIL 实测字宽自动换行 + 连线穿框几何自检） |
| `scripts/verify_all.sh` | 一键自检全部可验证声明 |
| `examples/` | 发布记录正例 1 份 + 反例 3 份 + 校验日志 |

## 一键复跑

```bash
bash scripts/verify_all.sh          # 末行应为「ALL-PASS」，退出码 0
python3 scripts/gen_flowchart.py    # 重绘流程图（先跑几何自检）
bash scripts/pre_release_check.sh --record examples/release-record.good.yaml   # exit 0
bash scripts/pre_release_check.sh --record examples/release-record.bad-flag-string.yaml  # exit 4
```

依赖：Python 3.9+、PyYAML、Pillow；PDF 由 pandoc + WeasyPrint 生成；PNG 由 Inkscape 导出（均已附带产物，复跑非必需）。

## 文档结构

```
2929/
├── README.md
├── DELIVERY.md
├── docs/       # 主文档、流程图、命令清单、模板、验收对照
├── scripts/    # 发布记录校验、冒烟、流程图生成、一键自检
├── examples/   # 正反例与校验日志
└── artifacts/  # verify_all.sh 的输出日志（运行后生成）
```

## 假设（客户未确认前按默认执行）

1. Kubernetes 1.27+，不可变镜像标签发布，不使用 `latest`；
2. 前端静态包托管在开启版本化的对象存储 + CDN，可按对象版本回切；
3. 缓存为单实例 Redis 6+，业务键前缀 `ws:`，队列与分布式锁独立前缀（**回滚时禁止清理**）；
4. PostgreSQL 16 + Alembic，发布记录随代码入库 `deploy/release-record.yaml`。

若实际环境不同，只需按主文档附录 B 替换对应命令，S1–S6 的耗时预算与判定口径不变。

## 数据与保密

全部版本号、镜像地址、域名、账号均为虚构示例值；文档与脚本中**不含任何客户名称与真实个人信息/企业信息**。
