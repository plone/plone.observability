Emit the `viewletmanager` and `viewlet` spans in Plone. The render patch only
wrapped `zope.viewlet`'s `ViewletManagerBase.render`, which Plone's viewlet
managers (`plone.app.viewletmanager`'s `OrderedViewletManager` and
`BaseOrderedViewletManager`) replace without calling it: a Plone page had no
viewlet span at all. A viewlet that raises now also gives an error span.
