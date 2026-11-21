# What Operad Studio is

*This document is only for context. It is not a source of truth and may be out of date.*

Operad Studio is a local, single-user web app. It is installed on your machine, run there, and opened in a browser. All data stays on that machine.

It is a visual wrapper around scikit-learn. You assemble blocks into pipelines to process data and train machine learning models instead of writing the code by hand.

A project holds data files and any number of pipelines. A typical session is to create or open a project, upload a CSV, then add blocks to a pipeline. Blocks load data, scale or encode it, fit models, make predictions, and produce charts. Each block has inputs, outputs, and parameters. Pipelines are linear.

Fitted models and other outputs are stored as artifacts and can be used by later blocks. A pipeline can test a model, run predictions, and draw results from the same data.

The backend is FastAPI and the frontend is Vite/React. SQLite stores metadata such as projects and pipelines; data files, models, and other artifacts are stored on the filesystem.
