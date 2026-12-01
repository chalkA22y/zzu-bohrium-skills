# 示例案例：小样本图像分类的方法与实验章节

> 生成方式：确定性管线从 8 个材料来源抽取；正文数值均附来源定位 `[来源:位置]`；材料未给出的内容标注为“待作者确认”，不补造数值。

## 3.1 方法概览

本稿依据任务说明与随附材料整理，覆盖步骤、实验设置、参数、数据集与划分、对照实验、可复现性与限制六类要素。参数表 14 行、数据集/划分条目 8 条、基线 1 条、评价指标 3 条、命令 2 条。材料间的取值冲突 2 处、待确认缺口 6 项，均在第 3.8/3.9 节列出。

**六类要素覆盖自查**（“满足”=子项齐全，“部分”=有内容但缺子项，“缺失”=无内容）

| 要素 | 条目数 | 状态 | 缺失子项 |
|---|---|---|---|
| 步骤 | 6 | 满足 | — |
| 实验设置 | 15 | 满足 | — |
| 参数 | 14 | 满足 | — |
| 数据集与划分 | 8 | 满足 | — |
| 对照实验 | 1 | 部分 | baseline_version、same_budget_or_data |
| 复现与限制 | 13 | 部分 | code_version |

## 3.2 数据与划分

- dataset：CIFAR-10（来源 [S2:$.data.dataset]）
- version：torchvision-v1（来源 [S2:$.data.version]）
- image size：224（来源 [S2:$.data.image_size]）
- total size：60000 images (50000 train + 10000 test).（来源 [S8:L4]）
- preprocessing：resize to 224x224（来源 [S8:L7]）
- train ratio：0.9（来源 [S2:$.data.train_ratio]）
- val ratio：0.1（来源 [S2:$.data.val_ratio]）
- split ratio：90/10（来源 [S4:L6]）

## 3.3 实验设置

**硬件**

- gpu：4 x NVIDIA A100-SXM4-80GB（来源 [S3:L6]）
- accelerator：4 x A100（来源 [S3:L6]）
- accelerator：4 x NVIDIA A100（来源 [S3:L6]）
- accelerator：GPU（来源 [S3:L6]）
- cpu：AMD EPYC 7763 64-Core（来源 [S3:L7]）
- accelerator：CPU（来源 [S3:L7]）
- ram：512 GB（来源 [S3:L8]）
- accelerator：4 x A100 80GB（来源 [S4:L4]）
- gpu：0,1,2,3（来源 [S7:L13]）

**软件与环境**

- python：3.10.12（来源 [S3:L1]）
- torch：2.1.0（来源 [S3:L2]）
- torchvision：0.16.0（来源 [S3:L3]）
- cuda：12.1（来源 [S3:L4]）
- cudnn：8.9.2（来源 [S3:L5]）

**随机种子**

- random seed：42（来源 [S6:L1]）

**重复次数**

- repetitions：3（来源 [S2:$.evaluation.repeats]）

## 3.4 训练与评测步骤

1. **准备并划分数据集**（由材料条目整合） `[S2:$.data.dataset]`
   - 输入：数据集：dataset=CIFAR-10
   - 操作：按材料给出的预处理与划分说明加载并划分数据
   - 输出：训练/验证/测试子集（子集用途见材料）
   - 判断条件：划分比例/方式：train ratio=0.9; val ratio=0.1; split ratio=90/10
2. **配置运行环境与计算资源**（由材料条目整合） `[S3:L1]`
   - 输入：硬件：gpu=4 x NVIDIA A100-SXM4-80GB、accelerator=4 x A100；软件：python=3.10.12、torch=2.1.0
   - 操作：安装依赖并配置运行环境
   - 输出：可运行的训练/评测环境
   - 判断条件：版本以材料所列版本为准，缺项待确认
3. **按参数表配置并运行训练**（由材料条目整合） `[S2:$.train.batch_size]`
   - 输入：训练集 + 参数表（见 3.5）
   - 操作：按参数表设置超参数并运行训练命令
   - 输出：训练完成的模型/检查点（路径材料未给出则待确认）
   - 判断条件：轮数、早停等由材料参数决定；未给出则待确认
4. **在测试集上评测并与基线比较**（由材料条目整合） `[S6:L9]`
   - 输入：测试集 + 训练得到的检查点
   - 操作：运行评测命令并与基线对比
   - 输出：评价指标结果
   - 判断条件：指标定义见 3.6；统计方式未给出则待确认
5. 运行命令：`python train.py --config config.yaml --batch_size 128 --lr 0.0003 --epochs 50 --seed 42` `[S5:L3]`
6. 运行命令：`python evaluate.py --checkpoint outputs/best.pt --split test --batch_size 256` `[S5:L4]`

## 3.5 参数配置

| 参数 | 取值 | 单位 | 作用对象 | 来源 | 状态 |
|---|---|---|---|---|---|
| batch size | 128 | — | train | [S2:$.train.batch_size] | 来源冲突 |
| batch size（eval） | 256 | — | evaluation | [S2:$.evaluation.batch_size] | 已核验 |
| epochs | 50 | — | train | [S2:$.train.epochs] | 已核验 |
| gradient accumulation steps | 2 | — | train | [S2:$.train.gradient_accumulation_steps] | 已核验 |
| learning rate | 0.0003 | — | train | [S2:$.train.learning_rate] | 来源冲突 |
| lr scheduler | cosine | — | train | [S2:$.train.lr_scheduler] | 已核验 |
| num classes（model） | 10 | — | model | [S2:$.model.num_classes] | 已核验 |
| dataloader workers（data） | 8 | — | data | [S2:$.data.num_workers] | 已核验 |
| optimizer | adamw | — | train | [S2:$.train.optimizer] | 已核验 |
| precision | fp16 | — | train | [S2:$.train.precision] | 已核验 |
| repetitions（eval） | 3 | — | evaluation | [S2:$.evaluation.repeats] | 已核验 |
| random seed | 42 | — | train | [S2:$.train.seed] | 已核验 |
| warmup epochs | 5 | — | train | [S2:$.train.warmup_epochs] | 已核验 |
| weight decay | 0.05 | — | train | [S2:$.train.weight_decay] | 已核验 |

> 注：下表参数在材料间取值不一致，正文采用首个可核验/配置来源的值，差异保留待作者裁定。

## 3.6 基线与评价指标

**基线**

- resnet18_from_scratch（来源 [S6:L9]）
- 基线评测值：test accuracy = 0.861（来源 [S6:L9]）

**评价指标**

- train loss：0.301（来源 [S6:L7]）
- test accuracy：0.912（来源 [S6:L8]）
- test macro f1：0.909（来源 [S6:L8]）

## 3.7 可复现性清单

| 复现要素 | 状态 | 依据 |
|---|---|---|
| 代码提交/版本 | 待确认 | 材料缺失，待确认 |
| 运行环境 | 已给出 | [S3:L1] |
| 硬件资源 | 已给出 | [S3:L6] |
| 数据获取方式 | 已给出 | [S2:$.data.dataset] |
| 数据版本 | 已给出 | [S2:$.data.dataset] |
| 数据划分 | 已给出 | [S2:$.data.train_ratio] |
| 训练/评测命令 | 已给出 | [S5:L3] |
| 随机种子 | 已给出 | [S6:L1] |
| 重复次数 | 已给出 | [S2:$.evaluation.repeats] |
| 评测指标 | 已给出 | [S6:L7] |

## 3.8 限制条件与失效场景

- All experiments use a single dataset (CIFAR-10); results do not establish transfer to other domains.（来源 [S4:L3]）
- Only one hardware configuration (4 x A100 80GB) was tested, so throughput on smaller GPUs is unknown.（来源 [S4:L4]）
- No out-of-distribution or adversarial robustness evaluation was performed; the method fails silently on shifted input distributions.（来源 [S4:L5]）
- The 90/10 validation split is random but class-stratified; very small classes could make the validation estimate unstable.（来源 [S4:L6]）
- The log shows the engine auto-tuned batch_size to 64, while config.yaml declares 128; the effective batch size must be confirmed before reproduction.（来源 [S4:L7]）
- Known caveat: the test set is CIFAR-10 only; no out-of-distribution evaluation was run.（来源 [S8:L10]）

## 3.9 待作者确认与材料缺口

| # | 类别 | 严重度 | 待确认问题 | 证据 |
|---|---|---|---|---|
| 1 | code_version | medium | 未找到代码提交/版本（commit、tag 或 release），请作者补充复现所需代码版本。 | — |
| 2 | baseline_version | medium | 基线对象已给出，但未给出其版本/来源，请作者补充以便比较可复核。 | — |
| 3 | baseline_protocol | medium | 基线已给出，但未说明是否与本文方法同预算/同数据/同评测协议；请作者确认对照是否可比。 | — |
| 4 | metric_statistics | medium | 指标已给出，但未说明聚合与统计方式（均值/标准差/显著性检验/置信区间），请作者补充。 | — |
| 5 | conflict | high | 参数 `batch size` 在不同来源中取值不一致，需作者裁定。 | S2:$.train.batch_size=128; S5:L3=128; S6:L3=64; S7:L9=128 |
| 6 | conflict | high | 参数 `learning rate` 在不同来源中取值不一致，需作者裁定。 | S2:$.train.learning_rate=0.0003; S5:L3=0.0003; S6:L4=0.0003; S7:L10=1e-4 |

## 附录 A：来源图例

| 来源 ID | 文件 | 类型 | 用途 | 可读 | 行数 |
|---|---|---|---|---|---|
| S0 | task.md | doc | task | 是 | 13 |
| S_CASE | case.json | config | case | 是 | 30 |
| S2 | materials/config.yaml | config | material | 是 | 29 |
| S3 | materials/environment.txt | doc | material | 是 | 8 |
| S4 | materials/limitations.md | doc | material | 是 | 7 |
| S5 | materials/run.sh | code | material | 是 | 4 |
| S6 | materials/train.txt | log | material | 是 | 11 |
| S7 | materials/train.py | code | material | 是 | 22 |
| S8 | materials/data/README.md | doc | material | 是 | 10 |
