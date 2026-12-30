# reduct-tools

手法Reductingを支えるツール。このリポジトリもReductingで開発する。

作業を始める前に読む：

1. MED：[docs/med.md](docs/med.md)
2. エージェント向けガイド：reductの `docs/method/agent-guide.md`。reductが隣にcloneされていれば `../reduct/docs/method/agent-guide.md`、なければ https://github.com/yuta4030/reduct/blob/main/docs/method/agent-guide.md 。コミットメッセージの型も同じ場所の `templates/commit-message.md` にある。

ガイドの `<MEDのファイル>` は、このリポジトリでは `docs/med.md`。

## コマンド

ブランチのコミットを確かめる（コミットしたら実行する）：

```bash
python3 src/reduct.py lint
```

まだ人間が見ていない推測を一覧にする（Reflectingを始めるとき）：

```bash
python3 src/reduct.py guesses
```

MEDの箇所が、なぜそうなったかをたどる（「なんでこうなった？」と思ったとき）：

```bash
python3 src/reduct.py why Deciding/戦略
```

テスト：

```bash
python3 -m unittest discover -s tests
```
