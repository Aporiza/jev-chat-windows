package org.jevchat.mobile;

import java.net.URI;

/** Offline validation shared by the store and dialog; contains no credentials. */
public final class ApiConfiguration {
    private ApiConfiguration() { }
    public static final String TITLE = "API 接入与隐私声明";
    public static final String ACK = "我已阅读并了解 API 接入与隐私声明";
    public static final String PRIVACY = "密钥只在本机保存，项目不收集密钥、不上传项目方服务器。"
            + "Android 使用 AndroidKeyStore 管理 AES 密钥，以 AES-GCM 密文保存 API 密钥。\n"
            + "调用时会把密钥发送给你所选的 API 服务商用于认证，请确认并信任该地址；对话内容会发送给所选服务商处理，可能产生 API 费用。\n"
            + "不能承诺除本人外任何人绝不取得密钥：设备被入侵、其他有权限程序及服务商仍有风险。"
            + "这是功能信息告知，不是法律认证或绝对安全承诺。\n"
            + "密钥不回显，留空保留；更换地址会清除旧密钥，需重新填写。"
            + "删除本地密钥不等于在服务商处吊销，也不能撤回已发出的请求；如需吊销请到服务商管理页操作。";

    public static boolean validEndpoint(String endpoint) {
        try {
            URI uri = new URI(endpoint);
            return "https".equalsIgnoreCase(uri.getScheme()) && uri.getHost() != null
                    && uri.getUserInfo() == null && uri.getFragment() == null && uri.getQuery() == null
                    && uri.getPort() != 0 && uri.getPort() <= 65535;
        } catch (Exception e) { return false; }
    }

    public static boolean needsConsent(String oldEndpoint, String oldModel, String endpoint,
                                       String model, String newKey, boolean delete) {
        return !oldEndpoint.equals(endpoint.trim()) || !oldModel.equals(model.trim())
                || (!delete && !newKey.trim().isEmpty());
    }

    public static void validate(String oldEndpoint, String oldModel, String endpoint, String model,
                                String newKey, boolean delete, boolean consent) {
        if (!validEndpoint(endpoint) || model.trim().isEmpty() || model.length() > 150
                || newKey.length() > 2048 || newKey.contains("\n") || newKey.contains("\r"))
            throw new IllegalArgumentException("配置无效：请检查 HTTPS 地址、模型与密钥格式");
        if (!consent && needsConsent(oldEndpoint, oldModel, endpoint, model, newKey, delete))
            throw new IllegalArgumentException("请先勾选已阅读并了解 API 接入与隐私声明；新的 API 配置尚未保存");
    }
}