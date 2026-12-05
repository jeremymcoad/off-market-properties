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
      because it only works on your site and only for Street View images.

   streetViewOnCards: also use the Street View photo as the picture on the
   listing cards in the results list. Off by default: each card shown is a
   billed Google request (Google gives 10,000 free a month), so scrolling the
   list uses far more than opening listings. Cards use the assessor's photo
   or the aerial photo instead, which cost nothing. */
window.OMP_CONFIG = {
  googleMapsKey: "",
  streetViewOnCards: false
};
