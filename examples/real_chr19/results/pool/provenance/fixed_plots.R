# Fixed plotting module 1.0.0; source: 04-fig2.Rmd (see provenance).
suppressPackageStartupMessages({library(ggplot2);library(dplyr);library(tidyr);library(pheatmap)})
tool_cols <- c(
  scSNV          = "#4D4D4D",
  Strelka2       = "#A0A8C0",
  `cellsnp-lite` = "#F8766D",
  Varscan2       = "#E64B35",
  GATK           = "#00A087",
  Samtools       = "#F39B7F",
  Freebayes      = "#4DBBD5",
  Monopogen      = "#3C5488",
  SComatic       = "#5C4E8A",
  Monovar  = "#3A7D44",
  scAllele= "#F7C6A3"
) 

tool_order <- names(tool_cols)
check_tools <- function(x) { u <- setdiff(as.character(unique(x)),names(tool_cols)); if(length(u)) stop(paste("Missing caller colors:",paste(u,collapse=", "))) }
save_plot <- function(p,out,width=6,height=6) {ggsave(paste0(out,".pdf"),p,width=width,height=height,units="in");ggsave(paste0(out,".png"),p,width=width,height=height,units="in",dpi=120)}
stable_order <- function(values,tools,decreasing=FALSE) tools[order(if(decreasing) -values else values,match(tools,tool_order),na.last=TRUE)]
plot_precision_recall <- function(df,reference_name,out) {check_tools(df$Tool); df$Tool<-factor(df$Tool,levels=tool_order)
p1 <- ggplot(df, aes(x = Sensitivity, y = Precision, color = Tool)) +
  geom_point(size = 3, alpha = 0.8) +
  scale_color_manual(values=tool_cols) +
  scale_x_continuous(limits = c(0, 1), labels = scales::percent) +
  scale_y_continuous(limits = c(0, 1), labels = scales::percent) +
  theme_classic() +
  theme(legend.position = "right") +
  labs(title = "Precision vs. Recall",
       subtitle = reference_name,
       x = "Sensitivity (Recall)", y = "Precision", color = "Tool")   +
  theme(
         axis.text = element_text(size = 11),  # 坐标轴刻度字体
         axis.title = element_text(size = 13) # 坐标轴标题字体
       )

save_plot(p1,out)
invisible(p1)}
plot_f1 <- function(df,reference_name,out) {check_tools(df$Tool); vals<-tapply(df$F_measure,df$Tool,median,na.rm=TRUE); lev<-stable_order(vals,names(vals));df$Tool<-factor(df$Tool,levels=lev)
p2 <- ggplot(df, aes(x = Tool, y = F_measure, fill = Tool)) +
  geom_boxplot(alpha = 0.7, outlier.shape = NA) +
  geom_point(position=position_jitter(width=0.15,height=0,seed=1),size=1.5,alpha=0.6) + # 显示具体样本点
  scale_fill_manual(values=tool_cols) +
  theme_classic() +
  labs(title = "F1",
       x = "Tool", y = "F1") +
  theme(
    axis.text.x = element_text(angle = 45, hjust = 1),
    axis.text = element_text(size = 11),
    axis.title = element_text(size = 13),
    legend.position = "none"
  )


save_plot(p2,out)
invisible(p2)}
count_tables <- function(counts) {check_tools(counts$tool); counts_sum<-counts %>% group_by(tool) %>% summarise(mean_n=mean(n),sd_n=sd(n),.groups="drop");lev<-stable_order(counts_sum$mean_n,counts_sum$tool);counts$tool<-factor(counts$tool,levels=lev);counts_sum$tool<-factor(counts_sum$tool,levels=lev);list(counts=counts,summary=counts_sum)}
plot_variant_counts <- function(counts,out) {x<-count_tables(counts);counts<-x$counts
p1 <- ggplot(counts, aes(tool, n, fill = tool)) +
  geom_boxplot(outlier.shape = NA, alpha = 0.7) +
  geom_point(position=position_jitter(width=0.15,height=0,seed=1),alpha=0.6) +
  scale_fill_manual(values = tool_cols) +
  theme_bw() +
  labs(
    y = "Number of variants",
    x = "Variant caller",
    title = "Variant counts per tool across samples"
  ) +
  theme(legend.position = "none",
    axis.text.x = element_text(angle = 45, hjust = 1))

save_plot(p1,out)
invisible(p1)}
plot_variant_counts_summary <- function(counts,out) {x<-count_tables(counts);counts_sum<-x$summary
p2 <- ggplot(counts_sum, aes(tool, mean_n, fill = tool)) +
  geom_col(width = 0.6, alpha = 0.8) +
  geom_errorbar(
    aes(ymin = mean_n - sd_n, ymax = mean_n + sd_n),
    width = 0.2
  ) +
  scale_fill_manual(values = tool_cols) +
  theme_bw(base_size = 12) +
  labs(
    x = "Variant caller",
    y = "Mean number of variants"
  ) +
  theme(
    legend.position = "none",
    axis.text.x = element_text(angle = 45, hjust = 1),
    panel.grid = element_blank()
  )


save_plot(p2,out)
invisible(p2)}

plot_jaccard <- function(mat,out,title) {
 lev<-intersect(tool_order,rownames(mat));mat<-mat[lev,lev,drop=FALSE]
 # Complete finite matrices retain pheatmap defaults (Euclidean/complete).
 # Missing cells remain NA; clustering with undefined distances is disabled explicitly.
 cluster<-nrow(mat)>1 && all(is.finite(mat))
 draw<-function() pheatmap(mat,color=colorRampPalette(c("#F7F7F7","#74A9CF","#045A8D"))(100),breaks=seq(0,1,length.out=101),display_numbers=TRUE,number_format="%.2f",main=title,cluster_rows=cluster,cluster_cols=cluster,clustering_distance_rows="euclidean",clustering_distance_cols="euclidean",clustering_method="complete",na_col="#F7F7F7")
 pdf(paste0(out,".pdf"),width=6,height=5);draw();dev.off();png(paste0(out,".png"),width=6,height=5,units="in",res=120);draw();dev.off()
}
plot_reference_rank <- function(rank_plot,out) {
p_rank <- ggplot(rank_plot, aes(Tool, Sample, fill = Rank)) +
  geom_tile(color = "white", linewidth = 0.4) +
  geom_text(aes(label = Rank), size = 3.6, fontface = "bold") +
  facet_wrap(~Reference, nrow = 1) +
  scale_fill_gradientn(
    colors = c("#E64B35", "#F6C28B", "#F5E6AE",
               "#91C7C2", "#3C5488"),
    limits = c(1, 8),
    breaks = 1:8,
    name = "Rank"
  ) +
  labs(
    title = "Caller rankings across WES references",
    subtitle = "Ranks are calculated within each sample",
    x = NULL, y = NULL
  ) +
  theme_minimal(base_size = 11) +
  theme(
    panel.grid = element_blank(),
    axis.text.x = element_text(angle = 45, hjust = 1),
    strip.text = element_text(face = "bold")
  )


save_plot(p_rank,out,13,6.5)}
plot_reference_sensitivity <- function(summary_df,n_samples,out) {
p <- ggplot(summary_df, aes(y = Tool, x = Median)) +
  geom_vline(
    xintercept = 0, linetype = "dashed",
    color = "grey65", linewidth = 0.5
  ) +
  geom_segment(
    aes(x = Q1, xend = Q3, yend = Tool, color = Metric),
    linewidth = 1.2
  ) +
  geom_point(aes(color = Metric), size = 3) +
  facet_wrap(~Metric, nrow = 1, scales = "free_x") +
  scale_color_manual(values = c(
    "Precision" = "#3C5488",
    "Recall" = "#E64B35",
    "F1" = "#00A087"
  )) +
  scale_x_continuous(
    breaks = scales::breaks_pretty(n = 5),
    expand = expansion(mult = 0.1)
  ) +
  labs(
    title = "Performance changes across WES references",
    subtitle = attr(summary_df,"reference_direction"),
    x = "Change (percentage points)",
    y = NULL,
    caption = paste0("Points indicate median changes; horizontal lines represent IQR (n = ",n_samples,").")
  ) +
  theme_classic(base_size = 12) +
  theme(
    plot.title = element_text(size = 14, face = "bold"),
    plot.subtitle = element_text(size = 11, color = "grey35"),
    plot.caption = element_text(size = 9, color = "grey40", hjust = 0),
    strip.background = element_blank(),
    strip.text = element_text(size = 12, face = "bold"),
    axis.text = element_text(size = 10),
    panel.spacing.x = unit(1, "cm"),
    legend.position = "none"
  )


save_plot(p,out,12,5)}

plot_f1_pairwise <- function(df,out,validate_original=FALSE) {
 if(anyDuplicated(df[c("Sample","Tool")])) stop("Duplicate Sample-Tool")
 if(validate_original) stopifnot(length(unique(df$Sample))==14,nrow(df)==112)
 wide<-df %>% select(Sample,Tool,F_measure) %>% pivot_wider(names_from=Tool,values_from=F_measure)
 if(nrow(wide)<6 || anyNA(wide) || ncol(wide)<3) return("Disabled: requires complete pairing and at least 6 independent samples")
 df$F1<-df$F_measure;friedman<-tryCatch(friedman.test(F1~Tool|Sample,data=df),error=function(e) NULL);writeLines(if(is.null(friedman) || !is.finite(friedman$p.value)) "Not estimable" else capture.output(friedman),paste0(out,"_friedman.txt"))
 tools<-intersect(tool_order,names(wide));res<-bind_rows(lapply(combn(tools,2,simplify=FALSE),function(z){d<-wide[[z[1]]]-wide[[z[2]]];p<-if(all(d==0)) NA_real_ else suppressWarnings(wilcox.test(d,exact=FALSE)$p.value);data.frame(Tool1=z[1],Tool2=z[2],N=length(d),Mean_diff=mean(d),P_value=p)}))
 res$P_adj<-p.adjust(res$P_value,"holm");res$Significance<-ifelse(is.na(res$P_adj),"Not estimable",ifelse(res$P_adj<.001,"***",ifelse(res$P_adj<.01,"**",ifelse(res$P_adj<.05,"*","ns"))))
 write.table(res,paste0(out,".tsv"),sep="\t",row.names=FALSE,quote=FALSE)
 plot_df<-res %>% mutate(Tool1=factor(Tool1,levels=rev(tools)),Tool2=factor(Tool2,levels=tools),Delta_pp=Mean_diff*100,Label=sprintf("%+.1f\n%s",Delta_pp,Significance))
p <- ggplot(plot_df, aes(Tool2, Tool1, fill = Delta_pp)) +
  geom_tile(color = "white", linewidth = 0.8) +
  geom_text(aes(label = Label), size = 3.5, lineheight = 0.9) +
  scale_fill_gradient2(low = "#3C5488", mid = "white", high = "#E64B35",
                       midpoint = 0, name = "Mean ΔF1 (pp)") +
  coord_fixed() +
  theme_minimal(base_size = 12) +
  theme(panel.grid = element_blank(),
        axis.text.x = element_text(angle = 45, hjust = 1),
        axis.title = element_blank()) +
  labs(title = "Pairwise differences in F1-score",
       subtitle = "Mean paired F1 difference (percentage points)",
       caption = "* P < 0.05; ** P < 0.01; *** P < 0.001 (Holm-adjusted); ns: P >= 0.05; cells: row minus column")


save_plot(p,out,8.5,7);invisible(res)}
