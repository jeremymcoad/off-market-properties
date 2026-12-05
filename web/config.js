/* Site settings. This file is public: anything in it is visible to visitors.

   googleMapsKey: a Google Maps Platform API key, used to show a Street View
   photo for listings that have a street address. Leave it empty to show only
   "Open in Google Maps" and "Street View" links, which need no key.

   To set one up (Google Cloud console, Google Maps Platform > Credentials):
   1. Enable the "Street View Static API" for the project.
   2. Create an API key.
   3. Restrict it: Application restrictions > Websites, add your site's
      address (for example https://<user>.github.io/*), and API restrictions >
      Street View Static API only. A restricted key is safe to publish here,
      because it only works on your site and only for Street View images. */
window.OMP_CONFIG = {
  googleMapsKey: ""
};
