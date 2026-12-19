package com.cnyyield.common;

import lombok.AllArgsConstructor;
import lombok.Data;

/** 统一响应壳（概要设计 5.2）：{code, message, data}。 */
@Data
@AllArgsConstructor
public class ApiResponse<T> {
    private int code;
    private String message;
    private T data;

    public static <T> ApiResponse<T> ok(T data) {
        return new ApiResponse<>(0, "ok", data);
    }

    public static ApiResponse<Void> error(int code, String message) {
        return new ApiResponse<>(code, message, null);
    }
}
