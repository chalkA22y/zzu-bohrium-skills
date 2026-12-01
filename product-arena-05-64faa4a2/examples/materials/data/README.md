# Dataset notes

- Dataset: CIFAR-10, loaded through torchvision (version torchvision-v1).
- Total size: 60000 images (50000 train + 10000 test).
- Our split: the 50000-image training pool is divided 45000/5000 into train/validation (90/10);
  the official 10000-image test set is held out and only used once for the final test_accuracy.
- Preprocessing: resize to 224x224, random horizontal flip for training, normalization with
  mean=(0.4914, 0.4822, 0.4465) and std=(0.2023, 0.1994, 0.2010).
- Split randomisation: stratified by class using a fixed random seed; see config for seed.
- Known caveat: the test set is CIFAR-10 only; no out-of-distribution evaluation was run.
