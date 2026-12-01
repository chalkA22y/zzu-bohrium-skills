# 深度学习在蛋白质结构预测中的应用

近年来，深度学习显著推动了蛋白质结构预测的发展[1]。AlphaFold2 在 CASP14 评测中取得了接近实验精度的结果，引起了广泛关注[1]。

基于注意力机制的模型能够整合多序列比对信息，从而提升三维结构预测的准确性[2]。

RoseTTAFold 在保持较高精度的同时显著缩短了计算时间，说明端到端深度学习框架具有实际应用价值[3]。

已有研究指出，残差网络可以缓解深层网络的梯度消失问题，为后续模型设计提供了基础 [4]。

部分方法在缺乏同源序列时性能会明显下降 [3]。

我们预计该领域将在未来五年内持续快速发展。

## 模型结构与实验设置

\label{fig:pipeline}
图1 蛋白质结构预测的整体流程示意图。

表1 各方法在 CASP14 测试集上的性能对比。

公式(1) 损失函数定义为预测结构与真实结构之间的均方误差。
\label{eq:loss}

如图1所示，整体流程分为三个阶段；表1汇总了不同方法的精度；公式(1)给出了训练所用的目标函数。

## 参考文献

[1] JUMPER J, EVANS R, PRITZEL A. Highly accurate protein structure prediction with AlphaFold[J]. Nature, 2021, 596(7873): 583-589. https://doi.org/10.1038/s41586-021-03819-2
[2] VASWANI A, SHAZEER N. Attention is all you need[C]//Advances in Neural Information Processing Systems. 2017: 5998-6008. https://doi.org/10.5555/3295222.3295349
[3] BAEK M, DIMAIO F, ANISHCHENKO I. Accurate prediction of protein structures and interactions using a three-track neural network[J]. Science, 2021, 373(6557): 871-876. https://doi.org/10.1126/science.abj8754
[4] HE K, ZHANG X, REN S, et al. Deep residual learning for image recognition[C]//Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition. 2016: 770-778. https://doi.org/10.1109/cvpr.2016.90
[5] Deep learning for everything[J]. Journal of Unverifiable Results, 2020. https://doi.org/10.xxxx/fake.2020
[6] JUMPER J. Protein structure prediction using deep learning: a review[J]. Annual Review of Biochemistry, 2021, 90: 1-30. https://doi.org/10.1146/annurev-biochem-000000
[7] DEEPMIND, EMBL-EBI. AlphaFold Protein Structure Database[EB/OL]. (2022). https://alphafold.ebi.ac.uk/.
