from django.contrib.staticfiles.apps import StaticFilesConfig


class WesdomeStaticFilesConfig(StaticFilesConfig):
    """collectstatic skips static/src/: the Tailwind source (input.css) is only
    the input to `npm run css:build`; browsers load the built static/dist/output.css."""
    ignore_patterns = StaticFilesConfig.ignore_patterns + ['src/*', 'src']
