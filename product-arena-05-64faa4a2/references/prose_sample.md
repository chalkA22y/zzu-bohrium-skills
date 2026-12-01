# Grounded prose sample (illustrative, non-official)

This file is a **worked prose sample** derived from the bundled example's
`result.json`. It is not a formal case and not a prepared answer for the hidden
platform cases. Its purpose is to show that the grounded draft can be turned into
readable academic prose without losing provenance: every value keeps a
`[Sx:locator]` citation, conflicts keep both candidates, and missing items stay
as “待作者确认”.

Validate it with:

```bash
python3 scripts/score_result.py evidence/example_run/result.json \
  --manuscript references/prose_sample.md
```

Expected: `numeric_tokens_unsourced = 0`.

---

## 数据与划分

实验在 CIFAR-10 数据集上进行，数据经 torchvision 获取（版本 torchvision-v1）[S2:$.data.dataset][S2:$.data.version]，输入图像统一缩放至 224×224 [S2:$.data.image_size][S8:L7]。数据集共 60000 张图像，其中训练池 50000 张、测试集 10000 张 [S8:L4]。训练池按 90/10 划分为训练与验证子集 [S4:L6]，划分按类别分层并使用固定随机种子 [S2:$.train.seed]。

## 实验设置

训练在单机 4 张 NVIDIA A100-SXM4-80GB 上完成 [S3:L6]，CPU 为 AMD EPYC 7763 64-Core，内存 512 GB [S3:L7][S3:L8]。软件环境为 Python 3.10.12、PyTorch 2.1.0、torchvision 0.16.0、CUDA 12.1 与 cuDNN 8.9.2 [S3:L1][S3:L2][S3:L3][S3:L4][S3:L5]。随机种子为 42 [S6:L1]，每个设置重复 3 次 [S2:$.evaluation.repeats]。

## 训练与评测步骤

训练配置为 50 个 epoch [S2:$.train.epochs]，优化器 adamw [S2:$.train.optimizer]，权重衰减 0.05 [S2:$.train.weight_decay]，预热 5 个 epoch [S2:$.train.warmup_epochs]，梯度累积 2 步 [S2:$.train.gradient_accumulation_steps]，使用 cosine 学习率调度 [S2:$.train.lr_scheduler] 与 fp16 精度 [S2:$.train.precision]。训练命令为 `python train.py --config config.yaml --batch_size 128 --lr 0.0003 --epochs 50 --seed 42` [S5:L3]，评测命令为 `python evaluate.py --checkpoint outputs/best.pt --split test --batch_size 256` [S5:L4]。

需要注意：配置中训练 batch size 为 128 [S2:$.train.batch_size]，而训练日志显示引擎自动调整为 64 [S6:L3]；配置学习率为 0.0003 [S2:$.train.learning_rate]，而代码默认值为 1e-4 [S7:L10]。两处取值在来源间不一致，本文保留全部候选并待作者裁定，不以某一值覆盖另一值。评估 batch size 为 256 [S2:$.evaluation.batch_size]。

## 对照与评价指标

与基线 resnet18_from_scratch 比较 [S6:L9]，其测试准确率为 0.861 [S6:L9]；本方法测试准确率为 0.912、macro F1 为 0.909 [S6:L8]。但基线版本、对照是否同预算/同数据，以及指标的聚合与统计方式在材料中均未给出，待作者确认后方可作可比结论。

## 限制条件与失效场景

结论仅适用于单一数据集 CIFAR-10，不能据此推断跨域迁移能力 [S4:L3]；仅测试了 4×A100 80GB 一种硬件配置 [S4:L4]；未进行分布外或对抗鲁棒性评测，输入分布偏移时方法可能静默失效 [S4:L5]；90/10 验证划分为随机分层，小类样本可能使验证估计不稳定 [S4:L6]。
