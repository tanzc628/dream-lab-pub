# 函数在脚本里运行了多久

在仓库根目录运行下面这个纯代码例子。它会生成点并按三个焦距计算像素覆盖，写出新报告，不读取任何外部场景。

```sh
python -m profiler --mode replay --out demo.json --tool projection:coverage,project profiler/example/demo.py
```

报告包含被跟踪函数的进入和退出时间、线程、嵌套深度、来源哈希和各阶段统计。只跟踪指定模块中的 Python 函数。对区间取并集，以免父函数调用子函数时重复计时。函数独占时间只扣除被跟踪的子调用。异步 GPU 运算和未被跟踪的子进程需要单独计时。首次编译、加载和等待可能影响比例。

在自己的入口脚本中，可用 `from profiler import stage`，然后用 `with stage("fit"):` 标出拟合这段工作。运行前把仓库放在可导入路径。工具拒绝覆盖已有输出。首次运行和预热重放分别记录。

如果问题是作者能否更早交付，请使用 [开发成本对照](../effort/README.md)。
