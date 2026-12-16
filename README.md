# 無限詰将棋

[スマホで遊ぶ](https://yuta-ara.github.io/tsume-shogi/) ・ [長手数の実行記録](data/longmate/report.json) ・ [生成と公開](https://github.com/yuta-ara/tsume-shogi/actions/workflows/generate-original.yml)

## 15〜61手の新規問題

従来の `data/interest-v4` と `data/generated-python-qualified` を保持し、別の `data/longmate` に新作10,000問を追加する。旧問題は目標数に含めない。手数・セットを選んで、セット内を面白さ、戦闘力、ランダムで並べ替えられる。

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

### 実行と再開

GitHub Actions はmainへの生成コード反映、6時間ごとの定期実行、手動実行に対応する。最初の約300問、以後約2,000問または90秒ごと、終了時に、問題・集計・再開位置・未確定候補をまとめてmainへ保存する。中断時は最後の保存から再開する。目標到達後は生成をスキップする。成果物のアップロード処理は使わず、Pages上の問題数を確認する。

`data/longmate/report.json` の `outcomes` は試行ごとの判定件数、`engine_us` は判定別の累積マイクロ秒。複数プロセスの合算なので経過時間とは異なる。`unknown_proof` と `unknown_removal` は保留。`pending` は再試行待ちの実数。開始時点からの採用増加は `new`、累計は `total` で確認できる。

ローカルで試す場合はリポジトリ直下から実行する。保存先は同じため、試験用には別の作業コピーを使う。

```sh
git clone https://github.com/hnakada123/ShogiBoardQ.git ../ShogiBoardQ
git -C ../ShogiBoardQ checkout 9403424c70576de5825015c793e708552f4147cc
git clone https://github.com/hnakada123/Shidare.git ../Shidare
git -C ../Shidare checkout a13dc2e06fd6edff4ff553d153626b53fe6ca64c
python -m pip install python-shogi==1.2.2
bash longmate/build.sh ../Shidare
python longmate/test_proof.py
python library_long.py --upstream ../ShogiBoardQ --limit 100
node tests/audit-long.cjs
python -m http.server 8000
```

旧試作版の再生成には `build_game.py` とcshogiを使用する。新規の長手数生成には不要。
