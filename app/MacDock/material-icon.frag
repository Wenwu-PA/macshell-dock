#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 surfaceTone;
    vec4 secondaryTone;
    vec4 tertiaryTone;
    vec4 primaryTone;
    float surfaceOpacity;
    float pressBrightness;
};

layout(binding = 1) uniform sampler2D source;

void main()
{
    // Qt Quick textures and fragment output use premultiplied alpha.
    vec4 pixel = texture(source, qt_TexCoord0);
    vec3 rgb = pixel.rgb / max(pixel.a, 0.001);
    float luminance = dot(rgb, vec3(0.2126, 0.7152, 0.0722));
    vec3 lowMid = mix(surfaceTone.rgb, secondaryTone.rgb, 0.6);
    vec3 highMid = mix(secondaryTone.rgb, tertiaryTone.rgb, 0.55);
    vec3 tone = mix(surfaceTone.rgb, lowMid, smoothstep(0.05, 0.4, luminance));
    tone = mix(tone, highMid, smoothstep(0.4, 0.7, luminance));
    tone = mix(tone, primaryTone.rgb, smoothstep(0.7, 0.98, luminance));
    float alpha = pixel.a * mix(surfaceOpacity, 1.0, smoothstep(0.12, 0.82, luminance));
    fragColor = vec4(tone * pressBrightness * alpha, alpha) * qt_Opacity;
}
