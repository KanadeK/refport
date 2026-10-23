# RefPort 中文说明

在真正检出文件前，检查 Git 提交树的跨平台文件名问题。即使 Windows 无法检出某个提交，也可以先创建裸仓库，再运行检查。Python 3.11+、Git 2.30+；无 Python 运行时依赖。

```console
python -m pip install .
git clone --bare https://github.com/OWNER/REPOSITORY.git repository.git
refport repository.git --ref HEAD --format json
python examples/demo.py
```

仅检查已提交的对象树，包括保留设备名、大小写/Unicode 别名、父目录冲突、非法字符、长度预算。`--target windows|macos|portable` 选择规则；默认 portable。`--checkout-root-units 90` 以 UTF-16 单元指定未来检出根目录长度；0 关闭传统 Windows 路径长度提示。支持文本、JSON 和 SARIF 输出。

退出码：0 无已实现规则的发现；1 有发现（也包括未检查目标的符号链接和未递归检查的子模块）；2 输入、Git、超时或操作错误。Unicode 检查是保守启发式，不能完整模拟任何文件系统。只读 Git 对象，不重命名文件、不检出、不运行项目脚本。报告包含文件名，分享前应检查。

卸载：`python -m pip uninstall refport`。程序不创建配置或缓存；自行删除不再需要的虚拟环境、裸克隆和重定向报告。详细规则、资源上限和验证命令见 [英文 README](README.md) 与 [贡献说明](CONTRIBUTING.md)。
