# CI の無いリポジトリに、手元の合格の印を見る軽い CI を入れる

CI の無いリポジトリでは `ci_completed` の合格が記録されないので、マージのフックは窓口のマージを通さず、人が GitHub の画面でマージし続けることになる。テストを GitHub で回せない（回したくない）場合は、テストは手元で回し、CI は合格の印があるかだけを見る形にできる。ひな形は [`tools/templates/light-ci/`](../../tools/templates/light-ci/)。

## 提案

`python3 tools/presubmit.py pr --create` は、base に workflow が無く、その先頭のコミットに check run も commit status も無く、まだ提案していないリポジトリで `LIGHT_CI: offer repo=<OWNER/REPO>` を出す（`LIGHT_CI: unknown` は判定できなかっただけで、CI が無いという意味ではない）。窓口は人にマージを頼む返事の中で一度だけ提案し、その時点で記録する:

```bash
bash tools/journal_append.sh light_ci_offered repo=<OWNER/REPO> task=<task_id>
```

提案では次の 3 点を伝える。

- **手間**: 入れた後は、人が GitHub の画面でマージしなくてよくなる（通常のゲートを通る PR に限る。下の「導入の後」）
- **費用**: 非公開リポジトリでは GitHub Actions の無料枠を使う（短い実行でも枠は減る）
- **限界**: 印を付けるのは窓口で、第三者の検査ではない（下の「限界」）

**人が承認するまで、Actions の設定を変えず、workflow も足さない。**

## 導入

1. 人が承認する
2. 人がリポジトリの Settings → Actions で Actions を有効にする
3. 次の 4 つを置く PR を出す

   | ひな形 | 置き先 |
   |---|---|
   | `local-tests.yml` | `.github/workflows/local-tests.yml` |
   | `acceptance-check` | `.github/acceptance-check` |
   | `local-tests.sh` | `scripts/local-tests.sh`（先頭の `TEST_COMMAND` だけを書き換える） |
   | `README.md` | `docs/local-tests.md` |

4. 実物で確かめる: この PR に印が無いうちは `local-tests-passed` が落ちること。`run` → `mark` の後で実行し直す（`gh run rerun <run id> --repo <OWNER/REPO> --failed`）と通ること
5. **この最初の PR は人がマージする**（base に `.github/acceptance-check` がまだ無い）

## 導入の後

通常のゲート（宣言テストと CI の確認）に従う。

- 順番は `run <コミット>` → push → `mark <SHA> --repo <OWNER/REPO>`。印はコミットに付くので、`mark` を PR 作成より前に打てば、CI の 90 秒の待ちに間に合わせる必要が無い。落ちた後で印を付けたら、実行し直してから `/pr-watch-pane` を立て直す
- `registry/projects.md` の `presubmit` 列に `bash scripts/local-tests.sh run {head}` を書くと、提出前の確認が合格の記録まで作り、push の後に `mark` するだけになる
- テストのコミットだけを先に push する段取りは要らない。ゲートは、base の `.github/acceptance-check` が名指すチェックが head で成功し、head の `.github/workflows/` が base と同じなら通す
- ただしこの CI は head の印しか見ないので、**宣言テストが修正前に失敗することは CI では確かめられない**。窓口がテストのコミットをチェックアウトして `run` が失敗することを確かめる
- 宣言テストの無い PR は、これを入れてもゲートの扱いが変わらない。マージ承認の方式が `acceptance` なら、文書だけの変更を除いて止まる

## 限界

- 印を付けるのは窓口で、第三者の検査ではない。手でも付けられ、workflow は PR の側の内容で動く。防げるのは、テストの回し忘れと、落ちたままのマージ
- 印を取り下げても、実行済みの CI の合格は残る。印を付けたコミットが後の `run` で落ちると印は `failure` になるが、合格した `local-tests-passed` と記録済みの `ci_completed` はそのままで、ゲートは通りうる。そのコミットはマージせず、直したコミットを出す（CI を実行し直せば落ちる）
- main と合わせた後の結果は回さない
- 非公開リポジトリでは GitHub Actions の無料枠を使う
- 無視されるファイルは作業コピーに残ったまま使う
- 落ちたテストのやり直し、件数の突き合わせ、分割実行はひな形に無い。要るリポジトリが自分で足す
