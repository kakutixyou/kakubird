# To企画ワークスペースのフォルダー構成

`project-workspace.zip` を展開した構成です。収録されている42ファイルをすべて掲載しています。

```text
project-workspace/
├── ARCHITECTURE.md
├── README.md
├── requirements.txt
└── backend/
    ├── api/
    │   ├── project_workspace_server.py
    │   ├── services/
    │   │   └── tools/
    │   │       ├── project_collaboration/
    │   │       │   ├── model.py
    │   │       │   ├── store.py
    │   │       │   ├── traceability.py
    │   │       │   └── xmi_importer.py
    │   │       ├── project_design/
    │   │       │   ├── diagrams.py
    │   │       │   ├── source_analysis.py
    │   │       │   └── specification.py
    │   │       └── project_generation/
    │   │           ├── BuildPlan.py
    │   │           ├── BuildValidator.py
    │   │           ├── FileWriter.py
    │   │           ├── GeneratedFile.py
    │   │           ├── implementation.py
    │   │           ├── ProjectBuildService.py
    │   │           ├── proposal_build.py
    │   │           ├── ZipPackager.py
    │   │           └── scaffold/
    │   │               ├── app.py
    │   │               ├── business.js
    │   │               ├── business.py
    │   │               ├── index.html
    │   │               ├── README.md
    │   │               ├── requirements.txt
    │   │               ├── script.js
    │   │               └── style.css
    │   └── share_assets/
    │       └── project/
    │           ├── index.html
    │           ├── project_workflow.js
    │           ├── traceability.js
    │           ├── workspace.css
    │           ├── workspace.js
    │           ├── api/
    │           │   └── project_api.js
    │           ├── diagrams/
    │           │   └── design_workspace.js
    │           └── editors/
    │               ├── proposal_editor.js
    │               └── workflow_editor.js
    └── tests/
        ├── test_project_design.py
        ├── test_project_workspace.py
        ├── test_project_workspace_v02.py
        ├── test_project_workspace_v03.py
        ├── test_proposal_build.py
        └── test_proposal_workspace.py
```

## 起動と設計の入口

- 起動手順と依存ライブラリは `README.md` と `requirements.txt` にあります。
- 機器構成、状態遷移、層別クラス、シーケンス、タイミング図とソース解析の使い方は `ARCHITECTURE.md` にあります。
- `backend/api/project_workspace_server.py` がワークスペースの起動とAPIを担当します。
- `backend/api/services/tools/project_generation/scaffold/` は、企画書からアプリを生成するときに使うコードです。
- 企画書から生成したアプリのZIPでは、設計資料を `design/` に出力します。

