# 下轮开局速查（2026-12-09 深夜交接）

## 一句话状态
pilotmod v7(侦察仪器)已部署启动, 实例 v7test —— 开局先收测绘结果!

## 开局三步
```
1. wsl --shutdown 完全重启(铁律)
2. 若 v7test 实例还在: 直接收 RECON 结果(见下)
   若已死: 重起 boot(pilotmod-v7 已在 cpio 里,启动即重跑测绘)
3. 收测绘: grep -a RECON_RUN /root/fx30/fx30-qemu/runtime/analysis/menu-runs/v7test/console.log
   (注意: PILOTMOD输出实际在guest的/tmp/im.log, console里有部分泄漏;
    完整版用 enqueue.py + cat /tmp/im.log 读取)
```

## 已锁定的插入规格
- 位置: セットアップ大类新增第14项 `Pilot`
  (备选: item13セットアップオプション二级菜单第二页末尾)
- 内容: RAW Menu ON/OFF, Burst Menu ON/OFF, 英文
- 交付: Pilot框架(pilotmod preload链), 防变砖五层
- 关键情报: 操作カスタマイズ子菜单只有2行,容量余量大——
  与wildcard在a6700选的插入组同名,优先解剖它

## 手头全部牌
- v6: 补丁链完全验证(15/15可复现) —— pilot/modules/rawmenu/pilotmod-preload.c
- v7: 侦察仪器 —— pilotmod-v7.c, boot一次=菜单结构全图
- 格式知识: menu-insertion-mechanism.md(wildcard十步+FX30映射+解析链)
- 行表线索: u32 id数组+零槽(非a6700的24B行), 16B{id,desc}向量带空槽
- 内存工具: hostscan(u64)/hostbscan(字节)/hostmem(读写)/menufind.py(行扫描)
- 目标页帧: セットアップオプション页结构已截图存档

## 下轮作战序列
1. 收 RECON_RUN 输出 → 离线分析出行表精确格式
2. 解剖 操作カスタマイズ 父desc(2行组,最简单模板)
3. v8 = v7 + 真插入(空槽写id+克隆desc+行数+1)
4. 帧验证行出现 → 文本注入("Pilot"英文,uxc字符串方案)
5. 固化+防变砖校验全挂

## ★ 新情报: Pilot-fx30 官方移植已出现
- 仓库: https://github.com/giggity-flip/Pilot-fx30 (commit 495970b "Add Sony ILME-FX30 AP and CP UIPC v4 patch support")
- 已入库为 submodule: `reference/pilot-fx30/` (克隆: `git submodule update --init reference/pilot-fx30`)
- 开局口令 "测试Pilot-fx30官方移植": 从 `reference/pilot-fx30/targets/fx30/patch.json` 解剖,
  与本仓库 `pilot/targets/fx30/patch.json` (DRAFT v1, 岛空间 1035<1280 未解决) 对照, 再决定 v8 路线
