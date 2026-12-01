# Limitations and failure modes

- All experiments use a single dataset (CIFAR-10); results do not establish transfer to other domains.
- Only one hardware configuration (4 x A100 80GB) was tested, so throughput on smaller GPUs is unknown.
- No out-of-distribution or adversarial robustness evaluation was performed; the method fails silently on shifted input distributions.
- The 90/10 validation split is random but class-stratified; very small classes could make the validation estimate unstable.
- The log shows the engine auto-tuned batch_size to 64, while config.yaml declares 128; the effective batch size must be confirmed before reproduction.
