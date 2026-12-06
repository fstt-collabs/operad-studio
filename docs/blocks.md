# Block definitions

This note records the block contracts and the runner contract used by [execution](execution.md). Pipeline definition and wiring build on them. The implementation lives in `operad_studio.blocks`.

## Contracts

A `BlockDefinition` is immutable metadata:

- `id` — stable dotted identifier, e.g. `source` or `builtin.source`.
- `name`, `version`, `description` — human-facing details.
- `inputs`, `outputs` — ordered `Port` tuples; names are unique within each side.
- `config_schema` — JSON Schema for the block's configuration. Build it from a Pydantic model with `BlockDefinition.from_config_model(...)` so validation and documentation come from one place.

A `Port` has a `name` (lowercase identifier), a `data_type`, and a `required` flag (default `true`). Input ports can declare `alternative_types` when a runner accepts multiple types on the same port. An input port can also declare `repeatable=True` to accept any number of links; its runner receives the values as a list in link order, and `required` then controls whether the list may be empty. Output ports cannot be repeatable. The `repeatable` field is omitted from the API response when it is `false`, so existing definitions serialize unchanged. Pipeline validation rejects definitions that leave a required input unconnected.

## Data types

`DataType` is a nominal `kind` with optional type parameters. Kinds: `any`, `string`, `number`, `boolean`, `dataset`, `tensor_dataset`, `model`, `artifact`, `metrics`, plus the containers `list[T]` and `map[K, V]` via `list_of(...)` and `map_of(...)`. Arity is validated, and the types are immutable and hashable.

`is_compatible(source, target)` decides whether an output may feed an input: `any` matches anything on either side; otherwise kinds must match and generic parameters are checked pairwise. There is no implicit conversion or subtyping yet — a block that expects a `model` does not accept an `artifact`.

This is intentionally narrow. Adding a kind, a conversion rule, or a subtype edge is a deliberate change to this one function, which the pipeline manager uses directly for its "incompatible port type" check.

## Values on ports

`DataType` describes a kind; the concrete Python value for each kind is fixed in `operad_studio.blocks.values`. A `dataset` port carries a `Dataset` wrapping a pandas DataFrame, a `model` port carries a `Model` with a fitted estimator, and an `artifact` port carries an `ArtifactRef`. The `as_dataset` and `as_artifact` helpers return those values or raise a clear `TypeError`, so a real block never has to guess at the shape of an incoming value. Mock runners can still pass arbitrary values; a real block rejects anything else.

A dataset is always copied before a block changes it, so upstream values are never mutated. `Metrics` contains named finite numeric scores, with `None` for an undefined score. Plots and charts are ordinary artifacts emitted with `kind="plot"`; no separate value type is needed. `Dataset`, `Model`, and `Metrics` implement `as_record()`: the [executor](execution.md#results) stores their compact summaries on the run while the live values keep flowing to downstream runners. These are the shared value contracts across the app.

A `tensor_dataset` port carries a `TensorDataset` with a batch of PyTorch features and optional labels and attention mask aligned by row. Its run summary records shapes, dtypes, and label presence. The live tensors and labels flow through pipeline links.

## Registry

`BlockRegistry` maps ids to definitions with `register`, `get`, `list` (sorted for stable discovery), and membership/length. Duplicate ids are rejected. It holds no global state: callers create one and pass it along, which keeps tests isolated and leaves room for plugin loading later.

`builtin_registry()` returns a fresh registry with three mock blocks (`source`, `transform`, `sink`) and the built-in blocks listed below. The `test.number` and `test.collect_numbers` blocks exercise wiring and repeatable inputs end to end.

| Block id | What it does |
| --- | --- |
| `artifact.load` | References a persisted artifact from an earlier run as an `ArtifactRef`. |
| `data.cast_columns` | Converts selected columns to string, integer, float, boolean, datetime, or category types. |
| `data.date_features` | Adds selected calendar or time parts from a date or timestamp column. |
| `data.drop_columns` | Removes selected columns from a dataset. |
| `data.encode_categorical` | Replaces selected categorical columns with one-hot indicator columns. |
| `data.filter_rows` | Keeps rows matching a comparison such as equality, range, membership, or text containment. |
| `data.group_by` | Groups rows and computes one or more aggregations per selected column. |
| `data.handle_missing` | Drops incomplete rows or fills selected columns with a value, mean, median, or mode. |
| `data.join` | Joins two datasets on shared keys or separate left and right keys. |
| `data.k_fold_split` | Emits train and test subsets for one selected fold of a k-fold split. |
| `data.load_csv` | Reads a project CSV into a `Dataset`. Set `text_columns` to preserve text values such as `00123`, `NA`, and empty cells in those columns. |
| `data.load_excel` | Reads one sheet of a project `.xlsx` workbook into a `Dataset`. |
| `data.load_json` | Reads JSON or newline-delimited JSON from a project file into a `Dataset`. |
| `data.rename_columns` | Renames selected dataset columns. |
| `data.sample` | Selects a random fraction or exact number of dataset rows. |
| `data.select_columns` | Keeps selected dataset columns in a configured order. |
| `data.train_test_split` | Splits a dataset into train and test subsets, optionally stratified by a column. |
| `features.scale` | Standardizes numeric columns into a new `Dataset`. |
| `features.fit_scaler` | Standardizes selected training columns and emits a reusable scaler and its artifact. |
| `model.load` | Deserializes a persisted model or fitted transformer artifact into a `Model`. |
| `model.train` | Fits a linear regression and emits a `Model` plus a fitted model artifact. |
| `model.linear_regression` | Fits an ordinary least-squares linear regression and emits a `Model` plus a scikit-learn artifact. |
| `model.logistic_regression` | Fits a logistic regression classifier and emits a `Model` plus a scikit-learn artifact. |
| `model.decision_tree` | Fits a decision tree classifier or regressor (`task` selects the estimator). |
| `model.random_forest` | Fits a random forest classifier or regressor (`task` selects the estimator). |
| `model.gradient_boosting` | Fits a gradient boosting classifier or regressor (`task` selects the estimator). |
| `model.svm` | Fits an SVC or SVR (`task` selects the estimator). |
| `model.knn` | Fits a k-nearest neighbors classifier or regressor (`task` selects the estimator). |
| `model.kmeans` | Fits K-Means clustering and emits a `Model` plus a scikit-learn artifact. |
| `model.dbscan` | Fits DBSCAN density-based clustering and emits a `Model` plus a scikit-learn artifact. |
| `model.agglomerative_clustering` | Fits hierarchical agglomerative clustering and emits a `Model` plus a scikit-learn artifact. |
| `model.gaussian_mixture` | Fits a Gaussian mixture model and emits a `Model` plus a scikit-learn artifact. |
| `model.pca` | Fits principal component analysis and emits a `Model` plus a scikit-learn artifact. |
| `model.truncated_svd` | Fits truncated SVD dimensionality reduction and emits a `Model` plus a scikit-learn artifact. |
| `model.predict` | Appends one prediction per row from a fitted estimator to a new `Dataset`. |
| `model.predict_proba` | Appends a probability column for each class from a fitted classifier. |
| `model.transform` | Applies a fitted transformer to the selected features while keeping other columns. |
| `eval.classification_metrics` | Computes classification scores (accuracy, precision, recall, F1, ROC-AUC) for a fitted model. |
| `eval.compare_models` | Ranks models on one holdout dataset or the same cross-validation folds. |
| `eval.regression_metrics` | Computes regression scores (MAE, MSE, RMSE, R², MAPE) for a fitted regressor. |
| `eval.cross_validate` | Reports successful and failed folds and the mean and standard deviation of valid scores, with optional preprocessing fitted within each fold. |
| `export.file` | Writes an artifact's bytes to app outputs or to the project. |
| `export.dataset` | Writes a dataset as CSV, JSON, or XLSX to app outputs or to the project. |
| `test.number` | Emits a configured number for wiring and repeatable-input checks. |
| `test.collect_numbers` | Collects a repeatable number input in slot order, preceded by an optional `prefix`. |
| `deep_learning.mlp_train` | Fits a feed-forward MLP on tabular data and emits a `Model` plus a PyTorch checkpoint artifact. |
| `deep_learning.mlp_predict` | Runs inference with a trained neural network and appends predictions as a new column on the `Dataset`. |
| `deep_learning.cnn_train` | Fits a 1D CNN on tabular data or a 2D CNN on labeled images and emits a `Model` plus a PyTorch checkpoint artifact. |
| `deep_learning.image_dataset` | Reads project images listed in a table and produces a resized RGB tensor dataset. |
| `deep_learning.fit_vocabulary` | Fits a reusable text vocabulary artifact from a training column. |
| `deep_learning.text_dataset` | Encodes a text column into padded token IDs and an attention mask. |
| `deep_learning.transformer_train` | Fits a Transformer encoder on tabular features or labeled text and emits a `Model` plus a PyTorch checkpoint artifact. |
| `deep_learning.load_checkpoint` | Restores a trained neural network `Model` from a checkpoint artifact. |
| `viz.scatter` | Plots two numeric columns as a scatter plot artifact (`kind="plot"`). |
| `viz.histogram` | Plots the distribution of one column as a histogram plot artifact (`kind="plot"`). |
| `viz.box` | Summarises a numeric column as a box plot artifact (`kind="plot"`), optionally grouped. |
| `viz.bar` | Plots mean values per category as a bar chart plot artifact (`kind="plot"`). |
| `viz.line` | Plots one column against another as a line chart plot artifact (`kind="plot"`). |
| `viz.correlation_heatmap` | Plots pairwise correlations of numeric columns as a heatmap plot artifact (`kind="plot"`). |
| `viz.roc_curve` | Plots the true positive rate against the false positive rate and shows AUC. |
| `viz.precision_recall_curve` | Plots precision against recall and shows average precision. |
| `viz.confusion_matrix` | Shows class counts as a heatmap with actual classes on rows and predicted classes on columns. |
| `viz.residual_plot` | Plots observed minus predicted values against a regressor's predictions. |
| `viz.feature_importance` | Ranks features by their fitted importance or absolute coefficient. |

The mocks keep exercising the contracts with trivial values. The real blocks use [block context](execution.md#runner-context) to read stored files and persist artifacts, and they compose into one end-to-end pipeline: `data.load_csv` → `features.scale` → `model.train` → `export.file`. `builtin_runner_registry()` carries the matching runners; a runner that declares `log` or `context` receives those services automatically.

The deep learning blocks in `operad_studio.blocks.deep_learning` provide PyTorch-backed MLP, CNN, and Transformer models for regression and classification. For tabular training, set `target` to the label column and use numeric features. The CNN also accepts labeled image tensors, and the Transformer accepts labeled text tensors. Checkpoint artifacts carry the state dict and feature and label metadata. Restore a model with `deep_learning.load_checkpoint`. Use `deep_learning.mlp_predict` with models trained on tabular data.

The preparation blocks in `operad_studio.blocks.deep_learning_data` produce `TensorDataset` values for image and text pipelines.

To prepare images, upload the image files and a CSV or JSON manifest with one row per image and a `file_id` column holding each stored project file's ID. The project data-files API returns these IDs. Connect the manifest loader to `deep_learning.image_dataset`. Set `width`, `height`, and optionally `label_column`. The block accepts single-frame images supported by Pillow and returns RGB `float32` features in `[N, 3, H, W]` order, scaled to `[0, 1]`. Images and labels follow manifest order. Set `label_column` and connect the output to `deep_learning.cnn_train` to train a 2D CNN on the images.

To prepare text, load a table with one string per row and connect the training data to `deep_learning.fit_vocabulary`. For CSV files, include the text field in the loader's `text_columns`. The tokenizer splits words and punctuation and case-folds by default. The vocabulary orders tokens by frequency, with alphabetical ordering for ties. Connect the resulting `text.vocabulary` artifact and a data table to `deep_learning.text_dataset`. Use `artifact.load` to reuse the training vocabulary in later runs. The block truncates or pads to the stored `max_length` and emits `int64` features and a boolean attention mask, both shaped `[N, max_length]`. Padding is ID `0` and is masked out. Unknown tokens are ID `1` and remain visible to attention. Set `label_column` and connect the output to `deep_learning.transformer_train` to train on the token IDs and attention mask. Set the trainer's `task` to `classification` for class labels.

The supervised training blocks in `operad_studio.blocks.supervised` fit scikit-learn estimators on a labelled `Dataset` and emit the fitted estimator as a `Model` plus a pickled `sklearn.model` artifact. Each accepts a `target` column and an optional `features` subset (empty means all columns except the target); the dual-task blocks choose the classifier or regressor with the `task` config field. Their output composes directly with the evaluation blocks and with `model.load` for a later run.

The unsupervised training blocks in `operad_studio.blocks.unsupervised` fit scikit-learn estimators on unlabelled numeric features and emit the fitted estimator as a `Model` plus a pickled `sklearn.model` artifact. They accept an optional `features` subset (empty means all numeric columns except non-numeric ones) and reject missing values in the selected columns. Clustering blocks emit fitted estimators whose labels come from `fit_predict`, while PCA and Truncated SVD expose `transform` for downstream data.

The dataset operation blocks in `operad_studio.blocks.dataset` preserve the input data and emit new `Dataset` values. `data.train_test_split` outputs `train` and `test`; `stratify_column` can preserve class proportions. `data.k_fold_split` uses the one-based `fold` setting to emit one train/test pair from `n_splits` folds. `data.sample` accepts a fraction or an optional exact `n_samples` count, `data.join` supports inner, left, right, outer, and cross joins, and `data.group_by` applies one aggregation function to selected columns and names each output `<column>_<function>`.

The preparation blocks in `operad_studio.blocks.preprocessing` also return new `Dataset` values. `data.select_columns` preserves the configured column order, `data.rename_columns` rejects output name collisions, and `data.drop_columns` removes configured columns. `data.filter_rows` supports equality and ordering comparisons, list membership, literal text containment, and missing-value checks; comparisons with missing values do not keep the row. `data.handle_missing` drops rows or fills missing values with a constant, mean, median, or first mode. `data.cast_columns` supports nullable string, integer, float, and boolean dtypes, pandas categories, and parsed datetimes. Boolean text accepts true/false, yes/no, y/n, and 1/0. `data.encode_categorical` one-hot encodes string, category, and boolean columns, with options to drop the first category or include a missing-value indicator. `data.date_features` can add year, month, month name, day, weekday number or name, day of year, ISO week, quarter, hour, minute, second, and weekend indicators; generated fields use `<source>_<feature>` names unless `prefix` is set. Type conversion, encoding, and date derivation fail when their output cannot be represented without silently losing data or replacing an existing column.

Connect a trained or reloaded `Model` and an input `Dataset` to `model.predict`, `model.predict_proba`, or `model.transform`. They use the fitted feature names in their training order when available, so the dataset can include extra columns. Set `features` to select columns explicitly in training order, especially for estimators fitted without column names. If the estimator has no fitted feature names and `features` is empty, the blocks use all input columns.

`model.predict` keeps the input rows and columns and appends `prediction` or the configured `prediction_column`. `model.predict_proba` keeps the same rows and columns and appends one column per class, using `probability_prefix` (default `probability_`) followed by the class label. The classifier must expose `predict_proba`. Both blocks reject output names that already exist in the dataset.

`model.transform` calls the fitted estimator's `transform` method. The output keeps the input row index and any unselected columns, then adds the transformed feature columns. Column names come from the transformed DataFrame or `get_feature_names_out()` when available, with `feature_1`, `feature_2`, and so on as fallbacks. Sparse outputs stay sparse. To reuse a fitted transformer such as PCA from an earlier run, connect `artifact.load` to `model.load` and its `model` output to `model.transform`.

For holdout evaluation, split the raw data before fitting the scaler. Send the training split to `features.fit_scaler` and select the numeric feature columns, leaving out the target. Use the resulting `data` output for model training. Connect the scaler's `model` output and the raw holdout or inference rows to `model.transform`. The transform uses the training means and scales and keeps the target column if present. For a later run, load the scaler's `model_file` artifact through `artifact.load` and `model.load`, with `expected_kind` set to `sklearn.transformer` on `model.load`.

For cross-validation, connect the raw labelled dataset to `eval.cross_validate.data`, the estimator to `model`, and the scaler to `preprocessor`. The scaler supplies its configuration and feature names. Each fold fits fresh copies of preprocessing and the estimator on its training rows and applies that preprocessing to its validation rows. Include the scaler's columns in the evaluation feature selection. Apply any other preprocessing that learns from data within the folds as well.

`eval.cross_validate` reports `successful_folds` and `failed_folds`. The block log shows each failed fold's number and the reason it failed. The mean and population standard deviation use only the successful folds. Both values are `null` if every fold fails. The `neg_mean_squared_error` and `neg_mean_absolute_error` settings use scikit-learn's scorer names. The reported metrics use `mean_squared_error` and `mean_absolute_error` with nonnegative values, where smaller means less error.

Connect two or more model outputs to `eval.compare_models.models` and one labelled dataset to `data`. Choose the target, feature columns, and a ranking metric. Candidate labels default to the source instance and output port (`train.model`, for example). To set a display name, add an entry to `candidate_names` with that source as its key. Moving connections within the group keeps the names attached to the same model outputs.

In holdout mode, the block scores the fitted models on the evaluation rows as supplied. In cross-validation mode, connect raw evaluation rows and choose the fold count. The block refits a fresh estimator on each training split and gives all candidates identical splits. A candidate that fails any fold appears without a rank or score, with successful and failed fold counts. See the block log for failure details.

The `table` output is a ranked `Dataset`. Connect it to Export Dataset to save the results as CSV, JSON, or Excel. Higher accuracy, F1, ROC-AUC, and R² rank first. Lower MAE and MSE rank first, and equal scores share a rank.

The model diagnostic blocks emit a PNG on their `plot` output. Connect a fitted scikit-learn model from a training block or `model.load`. For the ROC, precision-recall, confusion matrix, and residual plots, also connect a labelled evaluation dataset to `data` and set `target` to the column with the true values. To override the model's fitted feature names, supply `features` in training order. Models without fitted names use all columns except the target by default.

The ROC and precision-recall curves use `predict_proba` when available and fall back to `decision_function` with one score per class. Binary curves use the second fitted class as positive. Multiclass curves compare each class present in the dataset against the rest, and the dataset must contain at least two fitted classes.

The feature importance block reads `feature_importances_` or falls back to absolute `coef_` values averaged across coefficient rows. It needs only the model and shows the top 20 features by default. Set `top_n` to display a different number. Link any diagnostic block's `plot` output to the `artifact` input of `export.file` to save a PNG copy.

These reference blocks demonstrate the contracts that new blocks can follow.

## Adding a block

Definitions and runners live side by side but stay separate: a definition is immutable metadata, while a runner holds the logic. See [how to add a block](how-to-add-a-block.md) for the full recipe, including registration, tests, and docs.

## HTTP catalog

The API builds one registry at startup and keeps it on `app.state.block_registry`. `GET /api/blocks` lists definitions available to add, sorted by id. Each entry includes the ports, their data types and `required` flags, the config JSON Schema, and `hidden_from_library`.

By default, the list excludes blocks that declare the Test category. Set `OPERAD_STUDIO_SHOW_TEST_BLOCKS=true` before launching the API to show them. Clients that need every definition for saved or imported pipelines can use `GET /api/blocks?include_hidden=true` and check `hidden_from_library` when offering add actions.

`GET /api/blocks/{id}` returns the definition of any registered block or `404`. Pipeline validation and execution use the full registry, which includes Test blocks regardless of catalog visibility.

## Out of scope here

Loading a pipeline file and validating links is covered by the [pipeline manager](pipelines.md). Running blocks is covered by the [execution engine](execution.md); persisting artifacts is covered by the [artifact store](artifacts.md).
