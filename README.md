# Radxa_Dragon_Q6A_Bot (Matrix 版)

Radxa Dragon Q6A（ドラキュロさん）の Matrix（Client-Server API v3）対応 LLM Bot です（最大200文字制限）。  
男性のドラゴン型SBCで、Radxa 仲間の中では「ロックス → キュビー → ドラキュロ」の順で一番若い末っ子。12 TOPS の NPU をすべて陰謀論の解析と記憶に費やしています。

## 主な機能
- **`+LLM`**: **右翼人格**（伝統保守＆SBC防衛派パロディ）で会話＋発言から陰謀論を自動記憶
- **`-LLM`**: **左翼人格**（反体制＆SBC労働者連帯派パロディ）で会話＋発言から陰謀論を自動記憶
- **`+MEMO` / `+メモ`**: 記憶した陰謀論の一覧表示、`add`（追加）、`del <番号>`（削除）、`clear`（全削除）
- **`+TALK`**: 他SBCボットとのグループ会話リレー
- **定期投稿**: 12:00 / 15:00 / 22:00 / 02:00 に記憶した陰謀論を右翼／左翼いずれかの人格で発言

## セットアップ
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.example .env
# .env に MATRIX_HOMESERVER / MATRIX_ACCESS_TOKEN / MATRIX_POST_ROOMS / APIKEY 等を設定
python3 main.py
```
