package au.thegoodson.rollcall;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.RouteInfo;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.net.Inet4Address;

/** Tells the scanner which Wi-Fi or cable network this phone is on. Mobile data is left out on purpose. */
public class PhoneNetwork {
    private final ConnectivityManager manager;

    PhoneNetwork(Context context) {
        manager = context.getSystemService(ConnectivityManager.class);
    }

    @SuppressWarnings("deprecation") // the replacement only reports changes, and the scanner asks when it needs to know
    public String info() throws JSONException {
        JSONArray networks = new JSONArray();
        String gateway = "";
        for (Network network : manager.getAllNetworks()) {
            NetworkCapabilities can = manager.getNetworkCapabilities(network);
            LinkProperties link = manager.getLinkProperties(network);
            if (can == null || link == null || can.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
                    || !(can.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || can.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) continue;
            for (LinkAddress address : link.getLinkAddresses()) {
                if (address.getAddress() instanceof Inet4Address) networks.put(new JSONObject()
                        .put("name", String.valueOf(link.getInterfaceName()))
                        .put("ip", address.getAddress().getHostAddress())
                        .put("prefix", address.getPrefixLength()));
            }
            for (RouteInfo route : link.getRoutes()) {
                if (gateway.isEmpty() && route.isDefaultRoute() && route.getGateway() instanceof Inet4Address
                        && !route.getGateway().isAnyLocalAddress()) gateway = route.getGateway().getHostAddress();
            }
        }
        return new JSONObject().put("name", Build.MODEL).put("gateway", gateway).put("networks", networks).toString();
    }
}
