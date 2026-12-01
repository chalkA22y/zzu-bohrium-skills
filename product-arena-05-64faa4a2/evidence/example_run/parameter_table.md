# 参数表

| 参数 | 取值 | 单位 | 作用对象 | 来源 | 状态 |
|---|---|---|---|---|---|
| batch size | 128 | — | train | [S2:$.train.batch_size] | conflict |
| batch size（eval） | 256 | — | evaluation | [S2:$.evaluation.batch_size] | verified |
| epochs | 50 | — | train | [S2:$.train.epochs] | verified |
| gradient accumulation steps | 2 | — | train | [S2:$.train.gradient_accumulation_steps] | verified |
| learning rate | 0.0003 | — | train | [S2:$.train.learning_rate] | conflict |
| lr scheduler | cosine | — | train | [S2:$.train.lr_scheduler] | verified |
| num classes（model） | 10 | — | model | [S2:$.model.num_classes] | verified |
| dataloader workers（data） | 8 | — | data | [S2:$.data.num_workers] | verified |
| optimizer | adamw | — | train | [S2:$.train.optimizer] | verified |
| precision | fp16 | — | train | [S2:$.train.precision] | verified |
| repetitions（eval） | 3 | — | evaluation | [S2:$.evaluation.repeats] | verified |
| random seed | 42 | — | train | [S2:$.train.seed] | verified |
| warmup epochs | 5 | — | train | [S2:$.train.warmup_epochs] | verified |
| weight decay | 0.05 | — | train | [S2:$.train.weight_decay] | verified |
