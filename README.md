# 無限詰将棋

[スマホで遊ぶ](https://yuta-ara.github.io/tsume-shogi/) ・ [長手数の実行記録](data/longmate/report.json) ・ [生成と公開](https://github.com/yuta-ara/tsume-shogi/actions/workflows/generate-original.yml)

## Ver.1.21 の出題

[評価方式と実行手順](interest/README.md) ・ [採点と選別](https://github.com/yuta-ara/tsume-shogi/actions/workflows/interest.yml) ・ [手順の比較と評価](https://yuta-ara.github.io/tsume-shogi/review.html) ・ [旧問題集](https://yuta-ara.github.io/tsume-shogi/?legacy=1)

初回の独立採点で52,502問から60点以上の20,921問を選出。うち15〜61手は2,866問。[公開集計](data/selected/report.json) と [ゲーム用一覧](data/selected/manifest.json) は選別時に更新する。以下の longmate の採点・公開は従来の別カタログ用。新たな検証合格作は独立採点の all で通常出題に反映する。

## 15〜61手の新規問題

従来の `data/interest-v4` と `data/generated-python-qualified` を保持し、長手数の公開用データは `data/longmate` に置く。初回の10,000問は検証情報と採点項目を再利用して移行した。手数・セットを選んで、セット内を面白さ、戦闘力、ランダムで並べ替えられる。

### 作り方

[ShogiBoardQの問題集](https://github.com/hnakada123/ShogiBoardQ/tree/9403424c70576de5825015c793e708552f4147cc/data/tsumeshogi)の15〜69手各1,000問を種として使う。ファイルごとに検証記録のSHA-256を照合する。種そのものとその左右反転は新作に含めない。各問の `source` は生成方法、種の手数、コメントを除いた0始まりの行番号、候補番号を記録する。

- `suffix` では最長手順を2〜8手進め、途中の局面を新しい初形にする。
- `mutation` では金と同じ動きの駒の種類を変更し、玉方の持駒を調整する。取った後の利きや合駒が変わるため、新たに証明する。
- `reverse` では王手の駒を玉で取った形から2手戻す。打つ前の配置と持駒を復元し、合法な王手と応手を確認する。
- `splice` では別作品から抽出した初手の駒打ちと直後の取り方を、玉の位置を基準に別の手順の前に接合する。採用する手順は探索で決める。

[上流の一括生成スクリプト](https://github.com/hnakada123/ShogiBoardQ/blob/9403424c70576de5825015c793e708552f4147cc/scripts/generate_long_tsume_collections.py)には類似作を除く処理があり、無効化する引数は `--no-diversity`、CLI側は `--no-exclude-similar`。新経路はこの両方のフィルターを通さない。初形の絶対位置、成否、両者の持駒、手番を残して左右だけ正規化する。手数カウンターは無視し、平行移動・同じ解答・似た手順を許す。

### 検証

[ShidareのTsumeDfpnSearch](https://github.com/hnakada123/Shidare/blob/a13dc2e06fd6edff4ff553d153626b53fe6ca64c/src/tsume_dfpn.h)をC++から直接呼ぶ。python-shogiは局面編集に使う。旧生成器で使った検査用の攻方玉は追加しない。KomoringHeightsによる上流の証明は種の局面に対するもので、変更後はShidareで検証する。

1. 指定手数の最短詰みが確定した場合だけ次に進む。攻方の別の合法王手は手数無制限で不詰の証明を求める。最終手も同様に検査する。
2. 玉方の合法応手をすべて調べ、同じ長さの最長抵抗をすべてたどる。短く詰む変化は詰みを確認すればよく、別詰を許す。最長抵抗の終端で1か所でも攻方の持駒が余れば不採用とする。
3. 不要駒の定義は上流に合わせる。玉以外の盤上の駒または攻方の持駒を1枚ずつ玉方の持駒に移し、同手数・唯一解・駒余りなしを保つ除去が1通りでもあれば不採用。同種持駒の除去は1回で足りる。複数枚の同時除去は調べない。
4. 判定不能を不詰とみなさない。4プロセスで証明表を再利用し、探索上限に達した候補は別の待ち列へ移す。初回は45手未満で35,000ノード、それ以上で75,000ノード、再試行は最大9倍。保存するのは検証済みの最長手順のうち1本。ゲーム側は表示時に局面列を復元する。

### 面白さ

全問を合格後に採点する。初手の王手が3択以上で8点、捨て駒7点、単純交換が少なければ最大10点、合駒4点、不成9点、同じ駒で他にも王手できる場所がある限定打・限定移動は各3点、玉の移動1歩1点。意外性の目安は大駒を取らせる手や、王手が4通り以上ある局面で取らずに成らない手に3点。紛れは主手順上の別の王手の合計で最大30点。戦闘力には検証ノード数を使うため、キャッシュの影響を受ける。

## 工程を単独で動かす

[GitHub Actions](https://github.com/yuta-ara/tsume-shogi/actions/workflows/generate-original.yml) の Run workflow で main と stage を選ぶ。通常は追加生成に `all`、配点変更に `score` → `publish`、公開件数だけの変更に `publish` を使う。採点までで止めれば公開内容は変わらない。生成枠の指定は採用数とは異なる。同じ batch 名での再実行は続きからになり、新しい名前なら次の素材を追加する。空欄は実行IDを使う。

|工程とコマンド|読むデータ|書くデータ・責務|
|---|---|---|
|初回のみ `python longmate/run.py migrate`|旧公開JSON、旧キュー|検証情報と既存特徴量を移行。現在のリポジトリは移行済み|
|1 `python longmate/run.py generate --batch trial-01 --limit 12`|固定版の種、生成カーソル|生成条件、出典、初形、DFPNの手順と分岐を `material` に保存|
|2 `python longmate/run.py extract`|素材の記録済みの手順|途中図と分岐図を `candidate` に保存。探索は行わない|
|3 `python longmate/run.py verify`|未検証候補と既存問題ID|数理判定を `verdict`、合格した問題だけを `verified` に保存|
|4 `python longmate/run.py score --rescore`|合格問題、特徴量、採点設定|項目ごとの点数と合計、版を `scores` に保存。探索不要|
|5 `python longmate/run.py publish`|合格問題、採点結果、公開設定|手数ごとに合計点降順、同点はID順にし、100問以下に分割して公開用JSONを作成。Pagesへの反映はActionsから実行|

### 設定変更

- [score.json](longmate/config/score.json) は従来の10項目の配点、初手の閾値、交換と紛れの上限を定義する。版は `version` と設定内容のSHA-256の先頭16桁。算式を変えたら `version` も上げる。設定の変更は次の採点で自動検出する。`--rescore` は全件、通常の `score` は差分のみ。特徴量そのものを変更したときは `--refresh-metrics` で保存済み手順を再生できる。
- [publish.json](longmate/config/publish.json) の `default_limit` は手数ごとの上限で、`null` は全件。`limits` に `{"15": 500, "61": 100}` と書けば、その2手数だけ上限を個別指定できる。0でその手数を非公開にできる。全問を非公開にする操作、採点途中で版が混在した状態の公開は拒否する。公開対象から外しても検証・採点記録は残る。
- 設定を変えたらGitHub上で変更を保存し、対応する工程を実行する。ローカルで公開前に試すには `publish --output /tmp/preview` を使う。

### 再実行とデータ保持

生成の `--limit` は提案を試みる回数。同一batchの条件は変更できない。`extract --reextract` は保存中の素材を再読込し、`extract --from-verified` は過去の全合格問題の主手順を途中から切り出す。通常は15〜61手を扱う。`--minimum 11` で11手まで広げられる。`verify --max-checks 100` なら100件まで検証できる。

通常は検証後、処理済み素材と候補の盤面を片付ける。不合格にはIDと理由、判定不能には再試行に必要な出典と指し手の接頭部分を残す。判定不能は `verify --retry` で初形を復元し、探索枠を広げて再検証する。旧キューは原本のまま残す。再抽出のために素材を維持する場合だけ `--keep-work` を付ける。あとから `compact` で整理できる。未抽出の素材と未検証の候補は保持する。

### 探索情報の範囲

Shidareの `solve_line` が返すのは1本の手順。生成時にその途中の別王手と玉方の別応手についても探索し、詰み手順を取得できた分を親手順番号・分岐位置・置換手順で保存する。既定は素材当たり追加8本、分岐の深さ2までで、`--branches` と `--depth` で指定できる。ノード数・時間・重複展開の制限もあり、全分岐の網羅は保証しない。抽出は保存された枝を再帰的にたどる。余詰のある初形も素材になる。移行した問題には公開されていた主手順しかない。これらの制限は工程3の唯一性検査には適用しない。

### 保存形式と追跡

[.longmate/v2/index.json](.longmate/v2/index.json) に現在の分割ファイル、件数、生成位置、リクエスト、採点設定を保存する。各テーブルはIDの先頭1桁で16分割した gzip JSON Lines 形式で、各行は `[ID,値]`。IDは `identity.py` で正規化した初形のSHA-256。内容のハッシュを検査し、変更のあったファイルを書いてから索引を原子的に差し替える。読み込みは `Store().table('verified')[id]` などを使う。

- `material` は `sfen,target,source,batch,cap,ms,status,nodes,lines` などを保持する。`generated` は生成結果、`donors` は種のIDのみの索引。
- `candidate` は `sfen,plies,source,origin,path`、`links` は問題IDから抽出元ID・手順番号・経過手数への対応。`extracted` は処理済み条件。
- `verified` は `id,sfen,plies,pv,verification,solver_nodes,engine,source` と新規問題の由来。`verdict` は新たな試行ごとの最終判定、理由、試行回数、ノード数、所要マイクロ秒。旧合格問題の検証状態は `verified` にある。`retry` は保留分の復元情報。
- `metrics` は採点前の数値、`scores` は `version,points,total`。旧問題集の長手数部分は `data/longmate/manifest.json` が指すファイルのみを読み込む。旧ファイルを数え直しても公開件数とは一致しない。
- `run.py` は実行順とロック、`store.py` は分割保存、`native.py` は並列実行の担当。各工程の入口はコマンドと同名のPythonファイル。生成は `seeds.py` と `material.cpp`、検証は `check.cpp`、特徴量の計測は `features.cjs` を使用する。

### ローカルでの実行例

Linux、Python 3.12、Node.js、C++20を想定。生成と検証を含む初回のみ、リポジトリ直下で次を実行する。採点・公開データ作成だけならShidareのビルドや種の取得は不要。

```sh
git clone https://github.com/hnakada123/ShogiBoardQ.git upstream
git -C upstream checkout 9403424c70576de5825015c793e708552f4147cc
git clone https://github.com/hnakada123/Shidare.git shidare
git -C shidare checkout a13dc2e06fd6edff4ff553d153626b53fe6ca64c
python -m pip install python-shogi==1.2.2
bash longmate/build.sh shidare
python longmate/test_proof.py
python longmate/test_pipeline.py upstream
python longmate/run.py all --batch trial-01 --limit 12
node tests/audit-long.cjs
```

公開はGitHub Actionsからmainに保存する。[公開確認処理](longmate/delivery.py) はPagesの配信内容を照合し、GitHubが自動で作った該当リビジョンの一時アップロードだけを削除する。工程間の受け渡しにはGitを使う。

### 再開とテスト

- 生成は32枠、抽出は256素材、検証は64候補、採点は512問ずつ保存する。途中で止めたら同じ工程を再実行する。生成の再開には同じ batch と limit を指定する。採点の途中から再開するときは `--rescore` を外す。公開用分割ファイルは内容が同じなら書き換えず、最後にマニフェストを切り替える。
- Actionsは通常終了時に変更をGitへ保存する。手動実行で中断・失敗した場合も、後処理が動けば最後の正常な索引を確認し、作業状態だけを保存する。ランナーの強制終了などで後処理が実行できなかった場合は直近のGit保存分から再開する。
- Actionsの `test` は別領域で結合テストを実行する。`independence` はエンジン・種・Python追加ライブラリを用意せず、全件再採点して公開用データを再構築し、本番ファイルとバイト単位で比較する。設定変更を反映し終わった状態で使う。
- 初回の移行試験では旧10,000問の全項目を照合した。12枠で素材を追加し、抽出した101候補のうち合格35問を採点・公開対象にした。不合格39件と判定不能27件は公開データに含めていない。[実行ログ](https://github.com/yuta-ara/tsume-shogi/actions/runs/49779665768)


## Astra parallel generation

`astra-parallel.yml` is the consolidated producer: eight independent runners × four native workers, disjoint cursor reservations from a pinned main snapshot. Workers never write main or upload Actions artifacts; compressed deltas live in run-scoped temporary Git branches, removed only after successful publication. A single integrator deduplicates by canonical ID, merges proof evidence, scores and audits with unchanged eligibility rules, then pushes one publication. The next wave is dispatched until 10,000 eligible 7+ puzzles. Failed worker waves retain their temporary refs for inspection; rerun the failed jobs rather than starting a competing legacy producer. Legacy generators must remain paused.
