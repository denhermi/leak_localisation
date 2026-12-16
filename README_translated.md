# Project setup guide

This working directory can be used in three main ways:

- by using the existing Python virtual environment;
- by creating a new virtual environment and installing dependencies from the requirements file.
- by directly installing dependencies from the requirements file

## Prerequisites

Make sure you have Python 3.13.7 installed on your machine:

```powershell
python --version
```

If multiple Python versions are installed, you can also try:

```powershell
py --version
```

## Option 1: use an existing virtual environment

If a virtual environment already exists in the project (for example a `venv` folder), activate it from the working directory:

```powershell
.\venv\Scripts\Activate.ps1
```

Once the environment is active, the venv name usually appears in the command prompt.

You can then run the Python scripts normally with:

```powershell
python main.py
```

## Option 2: create a new virtual environment

From the working directory, create a virtual environment:

```powershell
python -m venv .venv
```

Then activate the environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

### Install dependencies

Install the project dependencies from the requirements file:

```powershell
pip install -r requirements.txt
```

## Project configuration

The main configuration is located in the file `config.py`. This file contains the global simulation parameters, the network selection, the leak size, and the sensor noise type.

### Global parameters

The following variables control the general behavior of the simulation:

- `nbr_hour = 24`: total simulation duration in hours.
- `time_step = 300`: simulation time step in seconds.
- `report_time = 300`: result recording frequency in seconds.
- `emitter_exponent = 0.9`: exponent used in the leak model.
- `error_flow_coef = 5`: error coefficient applied to flow.
- `n_processes = 14`: number of processes used for parallel computations.

### Choosing the network

The network used is controlled by the `NETWORK_TYPE` variable:

```python
NETWORK_TYPE = "network_2"
```

Two networks are available:

- `network_1`: uses the file `networks/Jilin.inp`.
- `network_2`: uses the file `networks/Net3_LPS.inp`.

To switch networks, simply change the value:

```python
NETWORK_TYPE = "network_1"
```

### Choosing the sensor noise level

The sensor noise level is controlled by the `SENSOR_NOISE_TYPE` variable:

```python
SENSOR_NOISE_TYPE = "sensor_noise_small"
```

Two levels are available:

- `sensor_noise_small`: low sensor noise.
- `sensor_noise_high`: higher sensor noise.

To use higher noise:

```python
SENSOR_NOISE_TYPE = "sensor_noise_high"
```

### Choosing the leak size

The leak intensity is controlled by the `LEAK_SIZE` variable:

```python
LEAK_SIZE = "small"
```

Two levels are available:

- `small`: small leak.
- `big`: large leak.

To use a larger leak:

```python
LEAK_SIZE = "big"
```

## Running the project

To run the simulation, execute `main.py`:

```powershell
python main.py
```

## Deactivating the virtual environment

To deactivate the virtual environment:

```powershell
deactivate
```
## Result

All the result is in `result` files
