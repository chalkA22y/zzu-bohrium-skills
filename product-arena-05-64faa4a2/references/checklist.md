# Reusable six-element checklist and author question bank

Use this checklist before accepting a methods/experiments section. It mirrors the
task's six required elements and the pipeline's gap categories.

## A. Steps

- [ ] Each procedure step has input, operation, output and a decision condition.
- [ ] Multi-step operations are not compressed into one sentence.
- [ ] Commands are copied exactly, not paraphrased.
- [ ] Each step cites a source locator.

## B. Experimental setup

- [ ] Training, validation and test flows are described separately.
- [ ] Hardware model, count and memory are stated.
- [ ] Framework, Python, CUDA and library versions are stated.
- [ ] Random seeds and number of repetitions are stated.
- [ ] No condition leaks between train/val/test.

## C. Parameters

- [ ] Every parameter has name, value, unit, target and source.
- [ ] Values in prose equal values in the table.
- [ ] Defaults in code are not silently presented as used values.
- [ ] Cross-source conflicts are listed, not resolved by guesswork.

## D. Datasets and splits

- [ ] Dataset name **and version** are given.
- [ ] Size and preprocessing are given.
- [ ] Split ratios and randomisation method are given.
- [ ] Each subset's purpose (train/val/test) is explicit.

## E. Baselines

- [ ] Baseline object and version are named.
- [ ] Same-budget / same-data conditions are stated.
- [ ] Metric and aggregation/statistics are stated.
- [ ] Baseline numbers are separated from proposed-model numbers.

## F. Reproducibility and limitations

- [ ] Code commit / version is given.
- [ ] Environment and hardware are given.
- [ ] Training and evaluation commands are given.
- [ ] Data access path is given.
- [ ] Seeds and repetitions are given.
- [ ] Limitations name concrete failure scenarios, not boilerplate.
- [ ] Unresolved items are handed to the author.

## Author question bank (generated when a category is missing)

1. 数据集的确切名称与版本是什么？规模与获取方式？
2. 训练/验证/测试如何划分？比例、分层方式与随机种子？
3. 使用的 GPU/CPU 型号、数量与显存？是否单机多卡？
4. Python、框架、CUDA/cuDNN 的精确版本？
5. 随机种子与重复次数？报告的是均值还是单次？
6. 训练与评测命令是什么？代码提交/分支/版本？
7. 基线对象及其版本？是否同预算、同数据、同评测协议？
8. 评价指标的定义、聚合方式与显著性检验？
9. 方法在什么条件下会失效？适用范围是什么？
10. 哪些数值是作者确认的，而不是从日志或配置推断的？


## Parameter table CSV header (copy into a spreadsheet)

```csv
name,display_name,value,unit,target,source_id,locator,quote,status,notes
```
