"""journal_automatique — génération automatique d'un journal d'école maternelle.

Le paquet expose le pipeline complet :
``loader → imaging → layout(justified, engine) → render``.
La représentation intermédiaire :class:`journal.models.PageLayout` sert de contrat
(sérialisable en JSON) entre le moteur de mise en page et les moteurs de rendu.
"""

__version__ = "1.1.0"
