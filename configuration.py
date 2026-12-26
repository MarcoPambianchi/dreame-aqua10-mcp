"""Paramètres privés, hors du dépôt. Pas de maison préconfigurée."""

import os
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dreame_cli.mcp_server import ToolError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


def repertoire():
    chemin = Path(os.environ.get("DREAME_HOME", Path.home() / ".local/share/dreame-aqua10-mcp"))
    depot = Path(__file__).resolve().parent
    if not chemin.is_absolute() or chemin.is_symlink() or chemin.resolve().is_relative_to(depot):
        raise ToolError("DREAME_HOME doit être un chemin absolu, hors du dépôt, sans lien symbolique final.")
    chemin.mkdir(mode=0o700, parents=True, exist_ok=True)
    infos = chemin.stat()
    if not chemin.is_dir() or infos.st_uid != os.getuid() or infos.st_mode & 0o077:
        raise ToolError("Choisir un dossier DREAME_HOME privé, appartenant à cet utilisateur, en mode 0700.")
    return chemin


class Parametres(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True, str_min_length=1)


class Sol(Parametres):
    carte_id: int
    carte: str
    piece_id: int
    piece: str
    sol: Literal["carrelage", "parquet"]


class Porte(Parametres):
    nom: str
    segment_mm: list[int] = Field(min_length=4, max_length=4)
    plan_mm: list[int] = Field(min_length=2, max_length=2)


class Plan(Parametres):
    carte_id: int
    origine_mm: list[int] = Field(min_length=2, max_length=2)
    niveau_mm: int
    portes: list[Porte] = Field(min_length=1)
    zones: dict[str, list[list[int]]]

    @model_validator(mode="after")
    def formes(self):
        for points in self.zones.values():
            if len(points) < 3 or any(len(point) != 2 for point in points):
                raise ValueError("Polygone invalide.")
        return self


class Destination(Parametres):
    carte: str
    piece: str
    enceinte: str | None = None
    # Attribution nominative par caméra ou mouvement récent d'un occupant unique.
    camera: bool = False
    zones: dict[str, str] = Field(default_factory=dict)


class Maison(Parametres):
    sols: list[Sol] = Field(default_factory=list)
    plans: list[Plan] = Field(default_factory=list)
    destinations: dict[str, Destination] = Field(default_factory=dict)

    @model_validator(mode="after")
    def coherence(self):
        if len({(s.carte_id, s.piece_id) for s in self.sols}) != len(self.sols):
            raise ValueError("Deux matériaux pour la même pièce.")
        if len({p.carte_id for p in self.plans}) != len(self.plans):
            raise ValueError("Deux plans pour la même carte.")
        for d in self.destinations.values():
            if not set(d.zones.values()).issubset(self.destinations):
                raise ValueError("Destination de zone inconnue.")
        return self


@lru_cache(maxsize=1)
def maison():
    chemin = repertoire() / "maison.toml"
    try:
        with chemin.open("rb") as entree:
            return Maison.model_validate(tomllib.load(entree))
    except FileNotFoundError:
        return Maison()
    except (ValidationError, ValueError, OSError):
        raise ToolError("Configuration maison.toml invalide. Voir examples/maison.example.toml.") from None
