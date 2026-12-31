# 手元のテストが通った変更だけを取り込む

GitHub ではテストを回しません。手元で全テストを回し、通ったコミットに印 (commit status `local-tests`) を付けます。CI (`.github/workflows/local-tests.yml`) は PR の先頭のコミットの印を見るだけで、取り込み前の確認は `.github/acceptance-check` が名指しする `local-tests-passed` の合格を見ます。

## 順番

テストのコマンドは `scripts/local-tests.sh` の先頭の `TEST_COMMAND` に書きます。bash で、対象のコミットをチェックアウトした作業コピーで実行します。

```bash
bash scripts/local-tests.sh run HEAD
git push
bash scripts/local-tests.sh mark <完全な SHA> --repo <OWNER/REPO>
```

- `run` は、手を入れたファイルと追跡していないファイルがあると失敗します。`.gitignore` されたファイルと用意済みの依存はそのまま使います
- コマンドが終了コード 0 で、テストの後も作業コピーが変わっていないときだけ合格を記録します。記録の無いコミットと、記録の後でコマンドを変えたコミットには `mark` できません
- 印を付けたコミットが後の `run` でテストに落ちると、その印を `failure` に付け直します (同じ clone から `mark` した分だけ)。すでに合格した CI の結果は残るので、CI を実行し直し、そのコミットは取り込まないでください
- CI は印が無ければ 90 秒待ってから落ちます。`mark` は push の直後 (PR を作る前でもよい) に打ってください。落ちた後で印を付けたときは、GitHub で実行し直します

## 確かめないこと

- 第三者の検査ではありません。印は手でも付けられ、workflow は PR の側の内容で動きます。防げるのは、テストの回し忘れと、落ちたままの取り込みです
- main と合わせた後の結果は回しません
- 無視されるファイルは作業コピーに残ったまま使うので、手元にしか無い物で通ることがあります
