# Guide de setup du projet

Ce dossier de travail peut etre exploite de deux manieres principales :

- en utilisant un environnement virtuel Python deja existant ;
- en creant un nouvel environnement virtuel puis en installant les dependances depuis le fichier de requirements.

## Prerequis

Assurez-vous d'avoir Python 3.13.7 installe sur votre machine :

```powershell
python --version
```

Si plusieurs versions de Python sont installees, vous pouvez aussi essayer :

```powershell
py --version
```

## Option 1 : utiliser un environnement virtuel existant

Si un environnement virtuel existe deja dans le projet, par exemple un dossier `venv`, activez-le depuis le dossier de travail :

```powershell
.\venv\Scripts\Activate.ps1
```

Une fois l'environnement active, le nom du venv apparait generalement au debut de la ligne de commande.

Vous pouvez ensuite lancer vos scripts Python normalement avec :

```powershell
python main.py
```

## Option 2 : creer un nouvel environnement virtuel

Depuis le dossier de travail, creez un environnement virtuel :

```powershell
python -m venv .venv
```

Activez ensuite l'environnement :

```powershell
.\.venv\Scripts\Activate.ps1
```

### Installer les dependances

Installez les dependances du projet depuis le fichier de requirements.

```powershell
pip install -r requirements.txt
```

## Configuration du projet

La configuration principale se trouve dans le fichier `config.py`. Ce fichier contient les parametres globaux de simulation, le choix du reseau a utiliser, la taille de la fuite et le type de bruit applique aux capteurs.

### Parametres globaux

Les variables suivantes controlent le comportement general de la simulation :

- `nbr_hour = 24` : duree totale de la simulation, en heures.
- `time_step = 300` : pas de temps de la simulation, en secondes.
- `report_time = 300` : frequence d'enregistrement des resultats, en secondes.
- `emitter_exponent = 0.9` : exposant utilise dans le modele de fuite.
- `error_flow_coef = 5` : coefficient d'erreur applique au debit.
- `n_processes = 14` : nombre de processus utilises pour les calculs paralleles.

### Choisir le reseau

Le reseau utilise est controle par la variable `NETWORK_TYPE` :

```python
NETWORK_TYPE = "network_2"
```

Deux reseaux sont disponibles :

- `network_1` : utilise le fichier `networks/Jilin.inp`.
- `network_2` : utilise le fichier `networks/Net3_LPS.inp`.

Pour changer de reseau, modifiez simplement la valeur :

```python
NETWORK_TYPE = "network_1"
```

Chaque reseau definit :

- le fichier `.inp` du reseau ;
- les capteurs de pression ;
- les capteurs de debit ;
- le noeud de fuite ;
- les noeuds a exclure ;
- les niveaux de bruit disponibles pour les capteurs.

### Choisir le niveau de bruit des capteurs

Le type de bruit applique aux capteurs est controle par la variable `SENSOR_NOISE_TYPE` :

```python
SENSOR_NOISE_TYPE = "sensor_noise_small"
```

Deux niveaux sont disponibles :

- `sensor_noise_small` : bruit faible sur les capteurs.
- `sensor_noise_high` : bruit plus eleve sur les capteurs.

Pour utiliser un bruit plus important :

```python
SENSOR_NOISE_TYPE = "sensor_noise_high"
```

### Choisir la taille de la fuite

L'intensite de la fuite est controle par la variable `LEAK_SIZE` :

```python
LEAK_SIZE = "small"
```

Deux niveaux sont disponibles :

- `small` : petite fuite.
- `big` : grosse fuite.

Pour utiliser une fuite plus grande :

```python
LEAK_SIZE = "big"
```

## Run the project

Pour lancer la simulation, Run the file `main.py`

## Quitter l'environnement virtuel

Pour desactiver l'environnement virtuel :

```powershell
deactivate
```


