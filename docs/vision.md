# What Operad Studio is

Operad Studio is a local, single-user web app. You install it on your machine, run it, and open it in your browser instead of launching it from a start menu. It is yours alone, and everything stays on your computer.

It is a visual wrapper around scikit-learn. Instead of writing glue code, you build pipelines in a node-based editor to process data and train machine learning models.

The flow is direct: open the app, create or open a project, upload a data file such as a CSV, then assemble a pipeline from blocks. Blocks load data, transform it with operations like scaling and encoding, fit models, make predictions, and create visuals. Each block has inputs, outputs, and parameters, and pipelines are linear.

Models and other results become artifacts that the rest of the pipeline can use. You can test a model, run predictions, and draw charts from the same flow, all through nodes.

A FastAPI backend serves the app, a Vite/React frontend provides the browser interface, and SQLite holds metadata such as projects. The actual data files, trained models, and outputs live on the filesystem.

That is the whole idea: a quiet, local place to turn data into models with blocks.
