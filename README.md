# 無限詰将棋

スマホ向けの詰将棋サイト。Python/cshogiで事前生成した問題を、JavaScriptの9×9盤面で解きます。玉方は最長の合法応手を自動選択します。持ち駒、成り・不成、ヒント、やり直し、次の問題に対応。

## 品質基準
- 指定手数で詰む唯一の攻方手を全分岐で検査。
- 指定手数より2手長い範囲まで別の詰み手を検査。
- 全検査対象の終端で攻方持ち駒なし。
- 配置駒・持ち駒を1枚ずつ除去して同手数以内の詰みが残らないか確認。
- 合法手・応手・局面の一致、左右反転重複を検査。攻方の玉は検査用で非表示。

探索範囲を超える余詰、無駄合、複数駒同時除去については完全保証しません。探索予算超過の候補は採用しません。

## 実行
```sh
python -m pip install cshogi
python build_game.py --count 100
python -m http.server 8000
```
ブラウザで http://localhost:8000 を開く。GitHub Actionsの Generate verified puzzles でも問題を生成します。

## 公開
GitHub Pages の Settings → Pages → Build and deployment → Source → Deploy from a branch → main / (root) を設定。生成済みの puzzles.json が必要です。ActionsのGITHUB_TOKENによるコミットはPagesのブランチ公開を起動しないため、生成後に通常のコミットで公開を起動します。
