# Models

[Documentation index](README.md)

![Models page](images/models.png)

## Searching

The search covers Hugging Face. By default it shows ready-to-run OpenVINO models from the
[OpenVINO](https://huggingface.co/OpenVINO) organization, both text models and vision-language models.

| Filter | Effect |
|---|---|
| Only OpenVINO/ | Turn off to search other publishers. A model must already be in OpenVINO format to run. |
| Hide unknown size | Hides models whose name does not say how many parameters they have. |
| Up to *N*B | Limits the number of parameters. |
| Sort | For example by downloads. |

## Reading a result

`4B · int4 · ~5.6 GB · Tight (21% RAM) · ~4 tok/s`

- **4B**: parameters, in billions. **int4 / int8**: how compressed the weights are; int4 is smaller and faster.
- **Comfortable / Tight / Too large**: how it fits this computer.
- **tok/s**: estimated speed. Sizes and speeds are estimates computed from the name and your memory bandwidth.

## Downloading

A progress bar appears in the model's row, and **Cancel** stops the download. A model counts as installed only
when its files match the recorded manifest, so an interrupted download never looks complete.

## Managing installed models

- **Use** selects the model and starts the server. If the server already runs another model, Chata asks first,
  because restarting interrupts whatever that model is doing.

  <img src="images/restart-dialog.png" alt="Confirmation before restarting the server" width="260">

- The **…** menu has **Verify / repair** (checks the file hashes and fetches what is wrong) and **Delete**.

## Gated models and rate limits

Some models require accepting terms on Hugging Face. Create a read token at
<https://huggingface.co/settings/tokens> and paste it in **Settings → Hugging Face**.

## Which features a model has

| Feature | Depends on |
|---|---|
| Images | The model being a vision-language model (the paperclip appears) |
| Model-driven web search | The model's chat template supporting tools; otherwise Chata searches for you |
| Reasoning | The model itself |

Not every family has been tried. If a model misbehaves, try one from a common family (Qwen, Gemma, LFM).
